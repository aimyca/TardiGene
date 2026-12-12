"""Data shown on the gene page: the fields that exist and the list of the missing ones."""

import re
from urllib.parse import quote

from django.urls import reverse

from .coding_sequences import coding_sequence
from .models import Record
from .templatetags.number_tags import thousands

NCBI_PROTEIN_URL = "https://www.ncbi.nlm.nih.gov/protein/{}"
NCBI_NUCLEOTIDE_URL = "https://www.ncbi.nlm.nih.gov/nuccore/{}"

# NCBI nucleotide accessions: "NC_000913.3", "CP012345", "AB123456.1"...
NCBI_ACCESSION = re.compile(r"^[A-Z]{1,6}_?[0-9]{5,}(\.[0-9]+)?$")

SEQUENCE_LINE = 60

# NCBI FASTA convention: ">XP_0001.1 description [Hypsibius exemplaris]"
SPECIES_IN_HEADER = re.compile(r"\[([A-Z][a-z]+(?: [a-z][a-z.\-]*){1,2})\]\s*$")

STRAND_LABELS = {"+": "+ (sens direct)", "-": "− (sens inverse)", "_": "− (sens inverse)"}
LENGTH_UNITS = {"protein": "acides aminés", "nucleotide": "paires de bases"}


def species_from_header(gene):
    """{"name", "url"} of the species written in the FASTA header, or None."""
    for text in (gene.gene_name, gene.gene_id):
        match = SPECIES_IN_HEADER.search(text or "")
        if match:
            name = match.group(1)
            url = None
            if Record.objects.filter(scientific_name=name).exists():
                url = reverse("species_detail") + "?species=" + quote(name)
            return {"name": name, "url": url}
    return None


def clean_sequence(gene):
    """Sequence without spaces or line breaks ("" when there is none)."""
    sequence = "".join((gene.seq or "").split())
    return "" if sequence.upper() == "NA" else sequence


def sequence_lines(sequence, width=SEQUENCE_LINE):
    """Sequence cut into lines of `width` letters, each with the position of its first letter."""
    starts = range(1, len(sequence) + 1, width)
    size = len(str(starts[-1])) if starts else 1
    return [{"position": str(start).rjust(size), "letters": sequence[start - 1:start - 1 + width]}
            for start in starts]


def fasta_filename(gene):
    """'<identifier>.fasta', without the characters that are forbidden in file names."""
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", gene.accession or "").strip("._")
    return f"{name or 'sequence'}.fasta"


def ncbi_url(gene, protein):
    """NCBI page of the gene: its protein, or the nucleotide entry of its identifier."""
    if protein:
        return NCBI_PROTEIN_URL.format(protein)
    if gene.sequence_type == "nucleotide" and NCBI_ACCESSION.match(gene.accession or ""):
        return NCBI_NUCLEOTIDE_URL.format(gene.accession)
    return None


def species_of(gene):
    """{"name", "url"}: species of the gene's assembly, otherwise read in the FASTA header."""
    if gene.assembly_id:
        name = gene.assembly.species.scientific_name
        return {"name": name, "url": reverse("species_detail") + "?species=" + quote(name)}
    return species_from_header(gene)


def build_gene_sheet(gene):
    """Context of the gene page: identification rows, missing fields, species, origin."""
    identification = []
    missing = []

    def row(label, value, url=None):
        identification.append({"label": label, "value": value, "url": url})

    # Name (the title is the name when there is one, otherwise the identifier)
    if gene.display_name:
        row("Nom du gène", gene.display_name)
        row("Identifiant", gene.accession)
    else:
        missing.append("nom du gène")

    if gene.gene_id != gene.accession and not gene.assembly_id:
        row("En-tête FASTA d'origine", gene.gene_id)

    if gene.sequence_length:
        unit = LENGTH_UNITS.get(gene.sequence_type, "")
        row("Longueur de la séquence", f"{thousands(gene.sequence_length)} {unit}".strip())
    else:
        missing.append("séquence")

    # Positions
    if gene.start is not None:
        row("Position de début", gene.start)
    if gene.end is not None:
        row("Position de fin", gene.end)
    if gene.start is None and gene.end is None:
        missing.append("positions")
    elif gene.start is None:
        missing.append("position de début")
    elif gene.end is None:
        missing.append("position de fin")

    # "." means an unknown strand
    if gene.strand in STRAND_LABELS:
        row("Brin", STRAND_LABELS[gene.strand])
    else:
        missing.append("brin")

    # Protein accession: no row when it only repeats the identifier
    protein = gene.display_protein_accession
    if not protein:
        missing.append("accession protéique")
    elif protein != gene.accession:
        row("Accession protéique", protein, NCBI_PROTEIN_URL.format(protein))

    # Biological origin (Genome and Transcriptome have no name: their number is shown)
    origin = []
    if gene.assembly_id:
        origin.append({"label": "Assemblage", "value": gene.assembly_id})
    elif gene.genome_id:
        assembled = {True: " (assemblé)", False: " (non assemblé)"}.get(gene.genome.is_assembled, "")
        origin.append({"label": "Génome associé", "value": f"Génome n° {gene.genome_id}{assembled}"})
    else:
        missing.append("génome associé")

    if gene.transcriptome_id_id:
        origin.append({"label": "Transcriptome associé",
                       "value": f"Transcriptome n° {gene.transcriptome_id_id}"})
    elif not gene.assembly_id:
        missing.append("transcriptome associé")

    sequence = clean_sequence(gene)
    # DNA of the gene (NCBI CDS file), only when the stored sequence is the protein
    cds = coding_sequence(gene) if gene.sequence_type == "protein" else ""

    return {
        "identification": identification,
        "missing": missing,
        "species": species_of(gene),
        "origin": origin,
        "protein_url": NCBI_PROTEIN_URL.format(protein) if protein else None,
        "ncbi_url": ncbi_url(gene, protein),
        "sequence_lines": sequence_lines(sequence),
        # Read by gene_detail.js (copy and FASTA download): original header, raw sequence
        "sequence_data": {"header": gene.gene_id, "sequence": sequence,
                          "filename": fasta_filename(gene)} if sequence else None,
        "cds_length": len(cds),
        "cds_lines": sequence_lines(cds),
        "cds_data": {"header": f"{gene.gene_id} CDS", "sequence": cds,
                     "filename": fasta_filename(gene).replace(".fasta", "_cds.fasta")} if cds else None,
    }
