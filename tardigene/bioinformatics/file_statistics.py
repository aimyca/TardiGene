"""
Assembly statistics for an imported species.

If the assembly is on NCBI, its published statistics are used (same code as the
"Ajouter une espèce" page). Every value NCBI does not give is computed from the
files sent by the contributor:

    genome (FASTA)        genome size, number of sequences, N50, %GC
    annotations (GFF/GTF) number of protein-coding genes
    proteins (FASTA)      number of proteins

BUSCO is never computed here (it needs the BUSCO tool and takes a long time).

Nothing is written to the database: collect_statistics() returns a dictionary
whose keys are the fields of the Assembly model.
"""

import gzip
import re

from .db_statistics import compute_n50, fetch_statistics

NCBI_ACCESSION = re.compile(r"^GC[AF]_\d{9}\.\d+$")

STAT_FIELDS = ("genome_size", "n_sequences", "n50", "gc", "genes", "proteins", "busco")

# Labels used in the messages and in the command output
LABELS = {
    "genome_size": "Taille du génome (pb)",
    "n_sequences": "Nombre de séquences",
    "n50": "N50 (pb)",
    "gc": "GC (%)",
    "genes": "Gènes codants",
    "proteins": "Protéines",
    "busco": "BUSCO complet (%)",
    "gene_density": "Densité génique (gènes/Mb)",
}


def open_text(path):
    """Open a text file, compressed (.gz) or not."""
    if str(path).endswith(".gz"):
        return gzip.open(path, "rt", encoding="utf-8", errors="replace")
    return open(path, "r", encoding="utf-8", errors="replace")


# GENOME (FASTA)

def genome_statistics(path):
    """
    Size, number of sequences, N50 and %GC of a genome FASTA file.

    The file is read line by line, so large genomes do not fill the memory.
    %GC is computed on A, C, G and T only (N and other letters are ignored).
    """
    lengths = []
    current = None
    gc = 0
    acgt = 0

    with open_text(path) as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue

            if line.startswith(">"):
                if current is not None:
                    lengths.append(current)
                current = 0
                continue

            if current is None:
                raise ValueError("Le fichier génome n'est pas au format FASTA "
                                 "(la première ligne doit commencer par « > »).")

            sequence = line.upper()
            current += len(sequence)
            g_c = sequence.count("G") + sequence.count("C")
            gc += g_c
            acgt += g_c + sequence.count("A") + sequence.count("T")

    if current is not None:
        lengths.append(current)

    if not lengths or sum(lengths) == 0:
        raise ValueError("Le fichier génome ne contient aucune séquence.")

    return {
        "genome_size": sum(lengths),
        "n_sequences": len(lengths),
        "n50": compute_n50(lengths),
        "gc": round(gc * 100 / acgt, 1) if acgt else None,
    }


# ANNOTATIONS (GFF3 / GTF)

GTF_GENE_ID = re.compile(r'gene_id\s+"([^"]+)"')
GFF_ID = re.compile(r"(?:^|;)ID=([^;]+)")
GFF_BIOTYPE = re.compile(r"(?:^|;)(?:gene_biotype|biotype|gene_type)=([^;]+)")


def annotation_statistics(path):
    """
    Number of protein-coding genes in a GFF3 or GTF file.

    GFF3: unique IDs of the "gene" features. When the file gives a biotype
    (NCBI, Ensembl), only "protein_coding" genes are counted; a gene split over
    several lines is counted once.
    GTF: unique gene_id of the CDS lines (only protein-coding genes have a CDS).

    The "##sequence-region" lines, when present, also give the length of each
    sequence: they are used for the genome size and the N50 when no genome
    file is sent.
    """
    gff_genes = {}          # gene ID -> biotype (or None)
    gtf_coding = set()
    gtf_all = set()
    region_lengths = {}

    with open_text(path) as handle:
        for line in handle:
            if line.startswith("##sequence-region"):
                parts = line.split()
                if len(parts) >= 4 and parts[2].isdigit() and parts[3].isdigit():
                    region_lengths[parts[1]] = int(parts[3]) - int(parts[2]) + 1
                continue

            if line.startswith("#") or not line.strip():
                continue

            columns = line.rstrip("\n").split("\t")
            if len(columns) < 9:
                continue

            feature, attributes = columns[2], columns[8]

            gtf_match = GTF_GENE_ID.search(attributes)
            if gtf_match:
                gtf_all.add(gtf_match.group(1))
                if feature == "CDS":
                    gtf_coding.add(gtf_match.group(1))
                continue

            if feature == "gene":
                id_match = GFF_ID.search(attributes)
                if id_match:
                    biotype = GFF_BIOTYPE.search(attributes)
                    gff_genes[id_match.group(1)] = biotype.group(1) if biotype else None

    if gff_genes:
        if any(biotype is not None for biotype in gff_genes.values()):
            genes = sum(1 for biotype in gff_genes.values() if biotype == "protein_coding")
        else:
            genes = len(gff_genes)
    elif gtf_all:
        genes = len(gtf_coding) or len(gtf_all)
    else:
        raise ValueError("Aucun gène trouvé dans le fichier d'annotations "
                         "(format GFF3 ou GTF attendu).")

    result = {"genes": genes}
    if region_lengths:
        lengths = list(region_lengths.values())
        result["genome_size"] = sum(lengths)
        result["n_sequences"] = len(lengths)
        result["n50"] = compute_n50(lengths)
    return result


# PROTEINS (FASTA)

def protein_statistics(path):
    """Number of sequences in a protein FASTA file."""
    count = 0
    with open_text(path) as handle:
        for line in handle:
            if line.startswith(">"):
                count += 1
            elif count == 0 and line.strip():
                raise ValueError("Le fichier de protéines n'est pas au format FASTA "
                                 "(la première ligne doit commencer par « > »).")
    if count == 0:
        raise ValueError("Le fichier de protéines ne contient aucune séquence.")
    return {"proteins": count}


# EVERYTHING TOGETHER

def gene_density(genes, genome_size):
    """Protein-coding genes per Mb (same formula as the comparison page)."""
    return round(genes / (genome_size / 1_000_000), 1) if genes and genome_size else None


def collect_statistics(accession=None, genome=None, annotation=None, proteins=None):
    """
    Statistics of an assembly: NCBI first, then the files for what is missing.

    Returns a dictionary with:
        the Assembly fields (genome_size, n_sequences, n50, gc, genes,
        proteins, busco, gene_density, assembly_level), None when unknown;
        "sources": where each value comes from ("NCBI" or "fichiers");
        "errors": problems met (NCBI unreachable, invalid file...).
    """
    result = {field: None for field in STAT_FIELDS}
    result.update(gene_density=None, assembly_level="", sources={}, errors=[])

    def fill(values, source):
        for field, value in values.items():
            if value is not None and result.get(field) is None:
                result[field] = value
                result["sources"][field] = source

    # 1. Published statistics
    accession = (accession or "").strip().upper()
    if NCBI_ACCESSION.match(accession):
        try:
            stats = fetch_statistics("NCBI", accession)
            fill({field: getattr(stats, field, None) for field in STAT_FIELDS}, "NCBI")
            result["assembly_level"] = stats.assembly_level or ""
        except ValueError as error:
            # Raised by the NCBI parser, already in French (accession not found)
            result["errors"].append(f"NCBI : {error}")
        except Exception:
            # Network problem, NCBI down, unknown accession (HTTP 404)...
            result["errors"].append(f"NCBI : impossible de récupérer les statistiques de "
                                    f"{accession} (NCBI injoignable ou accession introuvable).")
    elif accession:
        result["errors"].append(f"NCBI : « {accession} » n'est pas un numéro "
                                f"d'assemblage NCBI (GCA_… ou GCF_…).")

    # 2. Computed from the files, only for the missing values.
    # The genome file goes before the annotations: its sizes are exact,
    # the "##sequence-region" lines of a GFF are only a fallback.
    for path, compute in ((genome, genome_statistics),
                          (annotation, annotation_statistics),
                          (proteins, protein_statistics)):
        if not path:
            continue
        try:
            fill(compute(path), "fichiers")
        except FileNotFoundError:
            result["errors"].append(f"Fichier introuvable : {path}")
        except (OSError, ValueError) as error:
            result["errors"].append(str(error))

    density = gene_density(result["genes"], result["genome_size"])
    if density is not None:
        result["gene_density"] = density
        result["sources"]["gene_density"] = "calcul"

    return result
