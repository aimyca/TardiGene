"""
TardiGene - Analyse de séquences lancée depuis l'interface web
================================================================

BLASTn : recherche d'une séquence contre les génomes de TardiGen
          (bases créées avec blast_db.create_blast_db).
MAFFT  : alignement multiple de séquences fournies par l'utilisateur.

Les bases BLAST sont cherchées dans les dossiers settings.BLAST_DB_DIRS,
avec un sous-dossier par génome :

    data/blast_db/Hypsibius_exemplaris/genome.nin (.nsq, .nhr ...)
    -> affichée « Hypsibius exemplaris » dans la page
"""

import re
import shutil
import subprocess
import tempfile
from io import StringIO
from pathlib import Path

from Bio import SeqIO
from django.conf import settings

from .blast import BLAST_TASKS, run_blast_multiple
from .fasta_utils import DNA_ALPHABET
from .mafft import run_mafft, prepare_mafft_input

MAX_UPLOAD_BYTES = 10 * 1024 * 1024   # 10 Mo par fichier envoyé
MAX_MAFFT_SEQUENCES = 200
MAX_ALIGNMENT_COLUMNS = 300           # colonnes affichées (l'alignement complet reste téléchargeable)
MAFFT_TIMEOUT = 300                   # secondes


# ---------------------------------------------------------------------------
# Bases BLAST disponibles
# ---------------------------------------------------------------------------

def _label(folder_name):
    """Hypsibius_exemplaris -> Hypsibius exemplaris ; une accession reste telle quelle."""
    if re.match(r"^(GC[AF]|GWH)", folder_name):
        return folder_name
    return folder_name.replace("_", " ")


def list_blast_databases():
    """Retourne {nom affiché: préfixe de la base BLAST} pour chaque base trouvée."""
    databases = {}

    for root in getattr(settings, "BLAST_DB_DIRS", []):
        root = Path(root)
        if not root.is_dir():
            continue

        for folder in sorted(p for p in root.iterdir() if p.is_dir()):
            # .nal = grosse base découpée en volumes (genome.00.nin, genome.01.nin...)
            index = sorted(folder.glob("*.nal")) or sorted(folder.glob("*.nin"))
            if not index:
                continue
            prefix = folder / index[0].name.split(".")[0]
            databases.setdefault(_label(folder.name), str(prefix))

    return databases


# ---------------------------------------------------------------------------
# BLASTn
# ---------------------------------------------------------------------------

# Amino acid letters (20 standard + B Z X J O U and the stop *)
AMINO_ACIDS = set("ACDEFGHIKLMNPQRSTVWYBZXJOU*")
PROTEIN_ERROR = ("Cette séquence semble être une protéine : "
                 "BLASTn n'accepte que des séquences nucléotidiques.")


def looks_like_protein(fasta_text):
    """
    True if a sequence of the FASTA has letters outside the DNA alphabet and
    all of them are amino acid letters (E, F, I, L, P, Q...).
    U alone is RNA, not a protein. Other characters (digits, '-'...) are left
    to validate_fasta, which gives the usual « Caractères invalides » message.
    """
    try:
        records = list(SeqIO.parse(StringIO(fasta_text), "fasta"))
    except ValueError:
        return False

    for record in records:
        invalid = set(str(record.seq).upper()) - DNA_ALPHABET
        if invalid and invalid != {"U"} and invalid <= AMINO_ACIDS:
            return True

    return False


def run_blast_search(fasta_text, databases, evalue=1e-5, max_target_seqs=10,
                     perc_identity=0, task="blastn"):
    """
    Lance BLASTn de la séquence contre chaque base choisie.
    databases : {nom de l'espèce: préfixe de la base}
    Retourne la liste des alignements, triés du meilleur au moins bon.
    """
    if not fasta_text.strip():
        raise ValueError("Collez une séquence FASTA ou choisissez un fichier.")
    if looks_like_protein(fasta_text):
        raise ValueError(PROTEIN_ERROR)
    if not databases:
        raise ValueError("Sélectionnez au moins un génome de référence.")
    if shutil.which("blastn") is None or shutil.which("blastdbcmd") is None:
        raise RuntimeError(
            "BLAST+ (blastn, blastdbcmd) est introuvable sur le PATH du serveur."
        )

    with tempfile.TemporaryDirectory(prefix="tardigene_blast_") as tmp:
        query = Path(tmp) / "query.fasta"
        query.write_text(fasta_text.strip() + "\n", encoding="utf-8")

        hits = run_blast_multiple(
            query, databases, Path(tmp) / "results",
            evalue=evalue, max_target_seqs=max_target_seqs,
            perc_identity=perc_identity, task=task, num_threads=2,
        )

    for hit in hits:
        hit["target_id"], hit["target_url"] = clean_target_id(hit["sseqid"])

    return sorted(hits, key=lambda hit: (hit["evalue"], -hit["bitscore"]))


# Préfixes ajoutés par BLAST (-parse_seqids) devant les identifiants NCBI/ENA/DDBJ
NCBI_PREFIXES = ("gb", "emb", "dbj", "ref", "tpg", "tpe", "tpd")


def clean_target_id(sseqid):
    """
    Nettoie l'identifiant de la séquence cible et donne son lien NCBI si possible.
      'gb|MTYJ01000001.1|' -> ('MTYJ01000001.1', 'https://www.ncbi.nlm.nih.gov/nuccore/MTYJ01000001.1')
      'lcl|scaffold_12'    -> ('scaffold_12', None)
    """
    parts = [part for part in sseqid.split("|") if part]

    if len(parts) >= 2:
        accession = parts[1]
        if parts[0] in NCBI_PREFIXES:
            return accession, "https://www.ncbi.nlm.nih.gov/nuccore/" + accession
        return parts[-1], None

    return sseqid, None


# ---------------------------------------------------------------------------
# MAFFT
# ---------------------------------------------------------------------------

# Nucleotides (IUPAC codes), amino acids (with the stop *) and the gap "-"
# (an already aligned FASTA can be aligned again)
MAFFT_ALPHABET = DNA_ALPHABET | AMINO_ACIDS | {"-"}


def check_mafft_characters(records):
    """Refuses digits and symbols, with the same kind of message as BLASTn."""
    for record in records:
        invalid = set(str(record.seq).upper()) - MAFFT_ALPHABET
        if invalid:
            raise ValueError(
                f"Caractères invalides dans {record.id} : {' '.join(sorted(invalid))}. "
                "Seuls les nucléotides et les acides aminés sont acceptés."
            )

def prepare_blast_mafft(fasta_text, selected_hits):
    """
    Prépare un fichier FASTA contenant la séquence
    requête BLAST et les hits sélectionnés.
    """

    if not selected_hits:
        raise ValueError("Aucun hit BLAST sélectionné.")

    if len(selected_hits) + 1 > MAX_MAFFT_SEQUENCES:
        raise ValueError(
            f"{MAX_MAFFT_SEQUENCES} séquences maximum par alignement."
        )

    with tempfile.TemporaryDirectory(prefix="tardigene_blast_mafft_") as tmp:

        query_path = Path(tmp) / "query.fasta"
        output_path = Path(tmp) / "mafft_input.fasta"

        query_path.write_text(fasta_text, encoding="utf-8")

        prepare_mafft_input(
            query_path=query_path,
            selected_hits=selected_hits,
            output_path=output_path
        )

        return output_path.read_text(encoding="utf-8")
    
def run_mafft_alignment(fasta_text):
    """
    Aligne les séquences avec MAFFT.
    Retourne les données pour l'affichage et
    l'alignement complet au format FASTA.
    """

    records = list(SeqIO.parse(StringIO(fasta_text), "fasta"))

    if len(records) < 2:
        raise ValueError("MAFFT nécessite au moins deux séquences FASTA.")

    if len(records) > MAX_MAFFT_SEQUENCES:
        raise ValueError(
            f"{MAX_MAFFT_SEQUENCES} séquences maximum par alignement."
        )

    if any(len(record.seq) == 0 for record in records):
        raise ValueError("Une des séquences est vide.")

    check_mafft_characters(records)

    if shutil.which("mafft") is None:
        raise RuntimeError("MAFFT est introuvable sur le PATH du serveur.")

    with tempfile.TemporaryDirectory(prefix="tardigene_mafft_") as tmp:

        input_path = Path(tmp) / "input.fasta"
        output_path = Path(tmp) / "alignment.fasta"

        SeqIO.write(records, input_path, "fasta")

        run_mafft(
            input_path=input_path,
            output_path=output_path,
            num_threads=2,
            timeout=MAFFT_TIMEOUT
        )

        aligned = list(SeqIO.parse(output_path, "fasta"))

    if not aligned:
        raise RuntimeError("MAFFT n'a renvoyé aucun alignement.")

    aligned_fasta = "".join(
        f">{record.description}\n{str(record.seq).upper()}\n"
        for record in aligned
    )

    return build_alignment_view(aligned), aligned_fasta


def build_alignment_view(records):
    """
    Prépare l'affichage : chaque position est comparée à la 1re séquence (référence).
      same = identique, diff = différente, gap = trou (-),
      ins  = base présente là où la référence a un trou (insertion)
    Le % d'identité est calculé sur les positions sans trou.
    """
    reference = str(records[0].seq).upper()
    rows = []

    for record in records:
        sequence = str(record.seq).upper()
        cells = []
        matches = compared = 0

        for i, char in enumerate(sequence):
            ref_char = reference[i] if i < len(reference) else "-"

            if char != "-" and ref_char != "-":
                compared += 1
                matches += char == ref_char

            if i < MAX_ALIGNMENT_COLUMNS:
                if char == "-":
                    css = "gap"
                elif ref_char == "-":
                    css = "ins"
                elif char == ref_char:
                    css = "same"
                else:
                    css = "diff"
                cells.append((char, css))

        rows.append({
            "id": record.description or record.id,
            "cells": cells,
            "identity": round(100 * matches / compared, 1) if compared else None,
        })

    length = len(reference)
    return {
        "rows": rows,
        "length": length,
        "shown": min(length, MAX_ALIGNMENT_COLUMNS),
        "truncated": length > MAX_ALIGNMENT_COLUMNS,
    }
