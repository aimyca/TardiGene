"""
Import the genes of an assembly from its annotation (GFF3 or GTF).

Used by the genome preparation (NCBI annotation files) and by validated
imports of an annotation file. Every gene is linked to its assembly, so the
gene list can find the genes of a species. Importing the same assembly again
replaces its genes.
"""

import gzip
import re

from django.db import transaction

from .models import Gene

GFF_ATTRIBUTE = re.compile(r"(?:^|;)\s*([^=;]+)=([^;]*)")
GTF_ATTRIBUTE = re.compile(r'(\S+)\s+"([^"]*)"')

# Strand of the GFF file -> strand stored by the Gene model
STRANDS = {"+": Gene.Strand.PLUS, "-": Gene.Strand.MINUS}

BATCH_SIZE = 2000


def open_text(path):
    if str(path).endswith(".gz"):
        return gzip.open(path, "rt", encoding="utf-8", errors="replace")
    return open(path, "r", encoding="utf-8", errors="replace")


def parse_attributes(text):
    """Attributes of a GFF3 line ('ID=x;Name=y') or a GTF line ('gene_id "x";')."""
    if '"' in text:
        return dict(GTF_ATTRIBUTE.findall(text))
    return {key.strip(): value for key, value in GFF_ATTRIBUTE.findall(text)}


def read_genes(annotation_path):
    """
    Protein-coding genes of a GFF3/GTF file, as dictionaries.

    A gene written on several lines is kept once. When the file gives a
    biotype, only "protein_coding" genes are kept. The protein accession comes
    from the CDS lines (protein_id), linked to their gene through their parents.
    """
    genes = {}      # gene ID -> gene
    parents = {}    # feature ID -> parent ID (mRNA -> gene)
    proteins = {}   # gene ID -> protein accession

    with open_text(annotation_path) as handle:
        for line in handle:
            if line.startswith("#") or not line.strip():
                continue
            columns = line.rstrip("\n").split("\t")
            if len(columns) < 9:
                continue

            sequence_id, feature, start, end, strand = (
                columns[0], columns[2], columns[3], columns[4], columns[6])
            attributes = parse_attributes(columns[8])
            feature_id = attributes.get("ID") or attributes.get("gene_id")

            if feature == "gene" and feature_id:
                if feature_id in genes:
                    continue
                biotype = attributes.get("gene_biotype") or attributes.get("biotype") \
                    or attributes.get("gene_type")
                genes[feature_id] = {
                    "id": feature_id,
                    "name": attributes.get("Name") or attributes.get("gene_name")
                            or attributes.get("gene") or attributes.get("locus_tag") or feature_id,
                    "sequence_id": sequence_id,
                    "start": int(start), "end": int(end),
                    "strand": STRANDS.get(strand, Gene.Strand.UNKNOWN),
                    "biotype": biotype,
                }
            elif feature == "CDS":
                protein = attributes.get("protein_id")
                parent = attributes.get("Parent") or attributes.get("gene_id")
                if protein and parent:
                    gene_id = parent.split(",")[0]
                    # CDS -> mRNA -> gene (at most a few levels)
                    for _ in range(5):
                        if gene_id in genes or gene_id not in parents:
                            break
                        gene_id = parents[gene_id]
                    proteins.setdefault(gene_id, protein)

            if feature_id and attributes.get("Parent") and feature != "gene":
                parents[feature_id] = attributes["Parent"].split(",")[0]

    # GTF files often have no "gene" lines: build the genes from their CDS
    if not genes and proteins:
        raise ValueError("Le fichier d'annotations ne contient pas de lignes « gene ».")

    has_biotype = any(gene["biotype"] for gene in genes.values())
    result = []
    for gene_id, gene in genes.items():
        if has_biotype and gene["biotype"] != "protein_coding":
            continue
        gene["protein_accession"] = proteins.get(gene_id, "")
        result.append(gene)
    return result


def read_protein_sequences(proteins_path):
    """Protein accession -> sequence, from a protein FASTA file."""
    sequences = {}
    accession, parts = None, []
    with open_text(proteins_path) as handle:
        for line in handle:
            line = line.strip()
            if line.startswith(">"):
                if accession:
                    sequences[accession] = "".join(parts)
                accession, parts = line[1:].split()[0], []
            elif accession:
                parts.append(line)
    if accession:
        sequences[accession] = "".join(parts)
    return sequences


def short_gene_id(gff_id):
    """NCBI writes 'gene-RvY_00001': keep 'RvY_00001'."""
    return gff_id[5:] if gff_id.startswith("gene-") else gff_id


@transaction.atomic
def import_genes(assembly, annotation_path, proteins_path=None):
    """
    Replace the genes of an assembly by those of its annotation file.

    Returns the number of genes imported. The gene identifier is
    '<assembly>|<gene>', unique in the whole database.
    """
    genes = read_genes(annotation_path)
    if not genes:
        raise ValueError("Aucun gène codant trouvé dans le fichier d'annotations.")

    sequences = read_protein_sequences(proteins_path) if proteins_path else {}

    Gene.objects.filter(assembly=assembly).delete()
    Gene.objects.bulk_create(
        (Gene(
            gene_id=f"{assembly.id}|{short_gene_id(gene['id'])}",
            gene_name=gene["name"][:2047],
            start=gene["start"],
            end=gene["end"],
            strand=gene["strand"],
            protein_accession=gene["protein_accession"][:63],
            seq=sequences.get(gene["protein_accession"]),
            assembly=assembly,
        ) for gene in genes),
        batch_size=BATCH_SIZE,
    )
    return len(genes)


# GENE TABLE (CSV)
# One line per gene, with a header line; "," or ";" between columns.
# Only gene_id is required. Columns may be in any order; unknown ones are ignored.

CSV_COLUMNS = {
    "gene_id": "gene_id", "id": "gene_id", "identifiant": "gene_id",
    "gene_name": "gene_name", "name": "gene_name", "nom": "gene_name",
    "start": "start", "debut": "start", "début": "start",
    "end": "end", "fin": "end",
    "strand": "strand", "brin": "strand",
    "protein_accession": "protein_accession", "protein_id": "protein_accession", "proteine": "protein_accession",
    "sequence": "sequence", "seq": "sequence", "séquence": "sequence",
}


def _csv_position(value, line_number, column):
    value = (value or "").strip().replace(" ", "")
    if not value:
        return None
    if not value.isdigit():
        raise ValueError(f"Ligne {line_number} : « {column} » doit être un nombre entier (lu : {value}).")
    return int(value)


def read_genes_csv(csv_path):
    """
    Genes of a gene table (CSV), as dictionaries like read_genes() returns.

    Raises ValueError, with a French message, when the table cannot be used.
    """
    import csv

    with open_text(csv_path) as handle:
        lines = [line for line in handle if line.strip()]
    if len(lines) < 2:
        raise ValueError("Le tableau doit contenir une ligne d'en-tête et au moins un gène.")

    delimiter = ";" if lines[0].count(";") > lines[0].count(",") else ","
    rows = csv.reader(lines, delimiter=delimiter)
    header = [CSV_COLUMNS.get(name.strip().lstrip("﻿").lower()) for name in next(rows)]
    if "gene_id" not in header:
        raise ValueError("Colonne « gene_id » introuvable dans l'en-tête du tableau "
                         "(colonnes possibles : gene_id, gene_name, start, end, strand, "
                         "protein_accession, sequence).")

    genes, seen = [], set()
    for line_number, row in enumerate(rows, start=2):
        values = {column: (row[index].strip() if index < len(row) else "")
                  for index, column in enumerate(header) if column}
        gene_id = values.get("gene_id", "")
        if not gene_id or gene_id in seen:
            continue
        seen.add(gene_id)

        start = _csv_position(values.get("start"), line_number, "start")
        end = _csv_position(values.get("end"), line_number, "end")
        if start is not None and end is not None and start > end:
            start, end = end, start

        genes.append({
            "id": gene_id,
            "name": values.get("gene_name") or gene_id,
            "start": start,
            "end": end,
            "strand": STRANDS.get(values.get("strand", ""), Gene.Strand.UNKNOWN),
            "protein_accession": values.get("protein_accession", ""),
            "sequence": re.sub(r"\s+", "", values.get("sequence", "")).upper() or None,
        })

    if not genes:
        raise ValueError("Aucun gène lisible : la colonne « gene_id » est vide.")
    return genes


@transaction.atomic
def import_genes_csv(assembly, csv_path):
    """
    Add the genes of a gene table to an assembly; returns the number of genes.

    Unlike import_genes(), the other genes of the assembly are kept: a gene
    with the same identifier is replaced, the others are added.
    """
    genes = read_genes_csv(csv_path)
    gene_ids = [f"{assembly.id}|{gene['id']}"[:4095] for gene in genes]

    Gene.objects.filter(gene_id__in=gene_ids).delete()
    Gene.objects.bulk_create(
        (Gene(
            gene_id=gene_id,
            gene_name=gene["name"][:2047],
            start=gene["start"],
            end=gene["end"],
            strand=gene["strand"],
            protein_accession=gene["protein_accession"][:63],
            seq=gene["sequence"],
            assembly=assembly,
        ) for gene_id, gene in zip(gene_ids, genes)),
        batch_size=BATCH_SIZE,
    )
    return len(genes)
