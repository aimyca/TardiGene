import subprocess
from pathlib import Path
from .fasta_utils import validate_fasta, MAFFT_ALPHABET
from Bio import AlignIO
from Bio.Seq import Seq
from Bio.SeqRecord import SeqRecord
from Bio import SeqIO

def run_mafft(input_path, output_path, num_threads=2, timeout=300):
    input_path = Path(input_path, alphabet=MAFFT_ALPHABET)
    output_path = Path(output_path)
    records = validate_fasta(input_path, alphabet=MAFFT_ALPHABET)
    if len(records) < 2:
        raise ValueError("Au moins deux séquences sont nécessaires pour réaliser un alignement multiple.")
    if not isinstance(num_threads, int) or num_threads < 1:
        raise ValueError("Le nombre de threads doit être un entier positif.")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    command = [
    "mafft",
    "--auto",
    "--thread", str(num_threads),
    str(input_path)
    ]
    try:
        result = subprocess.run(
            command,
            check=True,
            capture_output=True,
            text=True,
            timeout=timeout
        )
    except subprocess.TimeoutExpired as e:
        raise RuntimeError(
            f"L'alignement MAFFT a dépassé {timeout} secondes."
        ) from e
    except subprocess.CalledProcessError as e:
        raise RuntimeError(
            f"Échec de l'alignement MAFFT : {e.stderr}"
        ) from e

    if input_path.resolve() == output_path.resolve():
        raise ValueError("Les fichiers d'entrée et de sortie doivent être différents.")
    output_path.write_text(result.stdout, encoding="utf-8")
    validate_alignment(input_path, output_path)
    return output_path

def validate_alignment(input_path, output_path):
    records = validate_fasta(input_path, alphabet=MAFFT_ALPHABET)    
    alignment = AlignIO.read(output_path, "fasta")
    if len(records) != len(alignment):
        raise ValueError("Le nombre de séquences avant et après alignement est différent.")
    input_ids = {record.id for record in records}
    output_ids = {record.id for record in alignment}
    if len(input_ids) != len(records):
        raise ValueError("Identifiants dupliqués dans le fichier FASTA d'entrée.")
    if len(output_ids) != len(alignment):
        raise ValueError("Identifiants dupliqués dans le fichier FASTA aligné.")
    if input_ids != output_ids:
        raise ValueError("Les identifiants des séquences avant et après alignement sont différents.")
    input_sequences = {
        record.id: str(record.seq).replace("-", "").upper()
        for record in records
    }
    output_sequences = {
        record.id: str(record.seq).replace("-", "").upper()
        for record in alignment
    }
    if input_sequences != output_sequences:
        raise ValueError("Les séquences originales ont été modifiées pendant l'alignement.")
    return True

def prepare_mafft_input(query_path, selected_hits, output_path):
    query_path = Path(query_path)
    output_path = Path(output_path)
    if not selected_hits:
        raise ValueError("Aucun hit BLAST sélectionné pour l'alignement.")
    if query_path.resolve() == output_path.resolve():
        raise ValueError("Les fichiers d'entrée et de sortie doivent être différents.")
    # Récupération de la query originale
    query_records = validate_fasta(query_path, single_sequence=True)
    records = [query_records[0]]
    # Préparation des hits BLAST
    for index, hit in enumerate(selected_hits, start=1):
        # Suppression des gaps
        sequence = hit["sseq"].replace("-", "").upper()
        # Vérification de la longueur génomique
        genomic_length = abs(hit["send"] - hit["sstart"]) + 1
        if len(sequence) != genomic_length:
            raise ValueError("La longueur de la séquence BLAST ne correspond pas aux coordonnées génomiques.")
        # Récupération des informations du hit
        species = hit.get("species", "unknown_species")
        species = species.replace(" ", "_")
        scaffold = hit["sseqid"].strip("|").replace("|", "_")
        start = hit["sstart"]
        end = hit["send"]
        strand = hit["sstrand"]
        # Construction de l'identifiant
        hit_id = f"hit_{index}_{species}_{scaffold}_{start}_{end}_{strand}"
        # Création du SeqRecord
        hit_record = SeqRecord(Seq(sequence), id=hit_id,description="")
        records.append(hit_record)
    # Vérification de l'unicité des identifiants
    ids = {record.id for record in records}
    if len(ids) != len(records):
        raise ValueError("Identifiants dupliqués dans les séquences à aligner.")
    # Création du dossier de sortie
    output_path.parent.mkdir(parents=True, exist_ok=True)
    # Enregistrement des séquences
    SeqIO.write(records, output_path, "fasta")
    # Validation du fichier FASTA généré
    validate_fasta(output_path)
    return output_path