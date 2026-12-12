"""DNA coding sequences of the NCBI genes, stored next to the genome in cds_sequences.sqlite."""

import gzip
import re
import sqlite3
import warnings

from Bio import BiopythonWarning
from Bio.Seq import Seq

from .gene_import import read_protein_sequences
from .genes_of_interest import genomes

INDEX_NAME = "cds_sequences.sqlite"

# >lcl|BDGG01000015.1_cds_GAV07386.1_1 [gene=RvY_17224] [protein_id=GAV07386.1] ...
PROTEIN_ID = re.compile(r"\[protein_id=([^\]]+)\]")
FRAME = re.compile(r"\[frame=([123])\]")


def index_path(species_name, accession):
    return genomes.download_folder(species_name, accession) / INDEX_NAME


def read_cds(cds_path):
    """Yield (protein accession, frame, DNA) for each CDS."""
    opener = gzip.open if str(cds_path).endswith(".gz") else open
    protein, frame, parts = None, 1, []
    with opener(cds_path, "rt", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            line = line.strip()
            if line.startswith(">"):
                if protein:
                    yield protein, frame, "".join(parts)
                found = PROTEIN_ID.search(line)
                protein = found.group(1) if found else None
                found = FRAME.search(line)
                frame = int(found.group(1)) if found else 1
                parts = []
            elif protein:
                parts.append(line.upper())
    if protein:
        yield protein, frame, "".join(parts)


def translates_to(dna, frame, protein):
    """True if the translated DNA gives this protein."""
    coding = dna[frame - 1:]
    coding = coding[:len(coding) - len(coding) % 3]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", BiopythonWarning)
        translated = str(Seq(coding).translate()).rstrip("*")
    protein = protein.rstrip("*")
    if translated == protein:
        return True
    # TTG, CTG... start codons are read as M
    return len(translated) == len(protein) and translated[1:] == protein[1:]


def build_index(cds_path, proteins_path, destination):
    """Keep the CDS whose translation matches the protein. Returns (kept, rejected)."""
    proteins = read_protein_sequences(proteins_path) if proteins_path else {}
    kept, rejected = 0, 0

    partial = destination.with_name(destination.name + ".part")
    if partial.exists():
        partial.unlink()
    connection = sqlite3.connect(str(partial))
    try:
        connection.execute("CREATE TABLE cds (protein TEXT PRIMARY KEY, sequence TEXT NOT NULL)")
        for protein, frame, dna in read_cds(cds_path):
            if protein in proteins and translates_to(dna, frame, proteins[protein]):
                connection.execute("INSERT OR REPLACE INTO cds VALUES (?, ?)", (protein, dna))
                kept += 1
            else:
                rejected += 1
        connection.commit()
    finally:
        connection.close()

    partial.replace(destination)
    return kept, rejected


def import_coding_sequences(species_name, accession, genome_file=None):
    """Download and index the NCBI CDS file. Returns (kept, rejected), or None if NCBI has none."""
    genome_file = genome_file or genomes.ncbi_genome_file(accession)
    cds = genomes.download_ncbi_cds(species_name, genome_file)
    if cds is None:
        return None
    _, proteins = genomes.download_ncbi_annotation(species_name, genome_file)
    return build_index(cds, proteins, index_path(species_name, accession))


def coding_sequence(gene):
    """DNA of the gene, or "" if there is none."""
    assembly = gene.assembly
    if not assembly or not gene.protein_accession:
        return ""
    path = index_path(assembly.species.scientific_name, assembly.id)
    if not path.is_file():
        return ""
    try:
        connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            row = connection.execute("SELECT sequence FROM cds WHERE protein = ?",
                                     (gene.protein_accession,)).fetchone()
        finally:
            connection.close()
    except sqlite3.Error:
        return ""
    return row[0] if row else ""
