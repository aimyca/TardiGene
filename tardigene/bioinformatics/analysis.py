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
ALIGNMENT_BLOCK = 60
MAX_ALIGNMENT_CELLS = 300_000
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

    if any(len(str(record.seq).replace("-", "")) == 0 for record in records):
        raise ValueError("Une des séquences est vide (ou ne contient que des tirets).")

    check_mafft_characters(records)

    # DNA and proteins cannot be aligned together
    kinds = {
        "ADN" if set(str(record.seq).upper().replace("-", "")) <= DNA_ALPHABET else "protéine"
        for record in records
    }
    if len(kinds) > 1:
        raise ValueError("Les séquences mélangent ADN et protéines : alignez-les séparément.")

    # ">seq one" and ">seq two" both have the identifier "seq": make them unique
    seen = {}
    for record in records:
        count = seen.get(record.id, 0) + 1
        seen[record.id] = count
        if count > 1:
            rest = record.description.split(None, 1)[1] if " " in record.description else ""
            record.id = f"{record.id}_{count}"
            record.description = f"{record.id} {rest}".strip()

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
    Prépare l'affichage, comme les alignements par paires de NCBI BLAST : chaque séquence
    est comparée à la 1re (référence), sur sa région alignée (Range), par blocs de 60.
    Les variants sont notés comme dans CtypApp : G946A, ins_G933, del_T940.
    """
    reference = str(records[0].seq).upper()
    length = len(reference)
    budget = MAX_ALIGNMENT_CELLS

    ref_position, count = [], 0
    for char in reference:
        if char != "-":
            count += 1
        ref_position.append(count if char != "-" else None)

    pairs = []
    for record in records[1:]:
        sequence = str(record.seq).upper().ljust(length, "-")
        paired = [i for i in range(length) if sequence[i] != "-" and reference[i] != "-"]
        pair = {"id": record.description or record.id, "short_id": record.id,
                "range": "—", "identities": "—", "gaps": "—", "variants": [], "blocks": [],
                "truncated": False}
        if paired:
            columns = [i for i in range(paired[0], paired[-1] + 1)
                       if sequence[i] != "-" or reference[i] != "-"]
            identities = sum(sequence[i] == reference[i] for i in columns)
            gaps = sum((sequence[i] == "-") != (reference[i] == "-") for i in columns)
            total = len(columns)
            pair.update({
                "range": f"{ref_position[paired[0]]} à {ref_position[paired[-1]]}",
                "identities": f"{identities}/{total} ({round(100 * identities / total)} %)",
                "gaps": f"{gaps}/{total} ({round(100 * gaps / total)} %)",
                "variants": list_variants(sequence, reference, columns, ref_position),
            })
            shown = columns[:max(ALIGNMENT_BLOCK, budget // 2)]
            budget -= 2 * len(shown)
            pair["truncated"] = len(shown) < len(columns)
            pair["blocks"] = pairwise_blocks(reference, sequence, shown)
        pairs.append(pair)

    return {
        "reference": records[0].description or records[0].id,
        "reference_id": records[0].id,
        "pairs": pairs,
        "length": length,
        "count": len(records),
    }


NUCLEOTIDE_CLASSES = {"A": "nt-a", "C": "nt-c", "G": "nt-g", "T": "nt-t", "U": "nt-t"}


def residue_class(char):
    """Classe CSS de couleur d'un caractère de l'alignement."""
    if char == "-":
        return "gap"
    return NUCLEOTIDE_CLASSES.get(char, "aa")


def pairwise_blocks(reference, sequence, columns):
    """Découpe une paire alignée en blocs Query / correspondance / Sbjct."""
    ref_before = [0] * (len(reference) + 1)
    seq_before = [0] * (len(sequence) + 1)
    for i in range(len(reference)):
        ref_before[i + 1] = ref_before[i] + (reference[i] != "-")
        seq_before[i + 1] = seq_before[i] + (sequence[i] != "-")

    def bounds(before, text, block):
        letters = [i for i in block if text[i] != "-"]
        return (before[letters[0]] + 1, before[letters[-1] + 1]) if letters else ("", "")

    blocks = []
    for start in range(0, len(columns), ALIGNMENT_BLOCK):
        block = columns[start:start + ALIGNMENT_BLOCK]
        ref_cells, match_cells, seq_cells = [], [], []
        for i in block:
            ref_char, char = reference[i], sequence[i]
            same = ref_char == char != "-"
            extra = "" if same else " mismatch"
            ref_cells.append((ref_char, residue_class(ref_char) + extra))
            seq_cells.append((char, residue_class(char) + extra))
            match_cells.append(("|" if same else " ", residue_class(char)))
        ref_start, ref_end = bounds(ref_before, reference, block)
        seq_start, seq_end = bounds(seq_before, sequence, block)
        blocks.append({"ref": ref_cells, "match": match_cells, "seq": seq_cells,
                       "ref_start": ref_start, "ref_end": ref_end,
                       "seq_start": seq_start, "seq_end": seq_end})
    return blocks


def list_variants(sequence, reference, columns, ref_position):
    """Liste les variants par rapport à la Query (ex. G946A, ins_G933, del_T940)."""
    variants, k = [], 0
    while k < len(columns):
        i = columns[k]
        char, ref_char = sequence[i], reference[i]
        if char != "-" and ref_char != "-":
            if char != ref_char:
                variants.append(f"{ref_char}{ref_position[i]}{char}")
            k += 1
            continue
        kind = "ins" if ref_char == "-" else "del"
        run = []
        while k < len(columns) and (reference[columns[k]] == "-") == (kind == "ins") \
                and (sequence[columns[k]] == "-") != (reference[columns[k]] == "-"):
            run.append(columns[k])
            k += 1
        if kind == "ins":
            after = next((ref_position[j] for j in range(run[0] - 1, -1, -1) if ref_position[j]), 0)
            variants.append(f"ins_{''.join(sequence[j] for j in run)}{after}")
        else:
            variants.append(f"del_{''.join(reference[j] for j in run)}{ref_position[run[0]]}")
    return variants
