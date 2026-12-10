from pathlib import Path
from Bio import SeqIO

DNA_ALPHABET = set("ACGTRYSWKMBDHVN")
PROTEIN_ALPHABET = set("ACDEFGHIKLMNPQRSTVWYBZXJOU*")

MAFFT_ALPHABET = DNA_ALPHABET | PROTEIN_ALPHABET | {"-"}


def validate_fasta(fasta_path, single_sequence=False, alphabet=None):
    if alphabet is None:
        alphabet = DNA_ALPHABET
    fasta_path = Path(fasta_path)
    if not fasta_path.is_file():
        raise FileNotFoundError(f"Fichier FASTA introuvable: {fasta_path}")
    records = list(SeqIO.parse(fasta_path, "fasta"))
    if not records:
        raise ValueError("Aucune séquence FASTA trouvée")
    if single_sequence and len(records) != 1:
        raise ValueError("Une seule séquence FASTA est requise")
    for record in records:
        sequence = str(record.seq).upper()
        if not sequence:
            raise ValueError(f"Séquence vide: {record.id}")
        invalid_chars = set(sequence) - alphabet
        if invalid_chars:
            raise ValueError(
                f"Caractères invalides dans {record.id}: "
                f"{', '.join(sorted(invalid_chars))}"
            )
    return records