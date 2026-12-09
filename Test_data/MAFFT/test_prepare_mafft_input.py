from tardigene.bioinformatics.blast import parse_blast_results
from tardigene.bioinformatics.mafft import prepare_mafft_input
from tardigene.bioinformatics.mafft import run_mafft
from Bio import AlignIO
from Bio import SeqIO

query_path = "Test_data/BLAST/queries/test_query.fasta"
blast_results_path = "Test_data/BLAST/results/test_results.csv"
output_path = "Test_data/MAFFT/prepared_sequences.fasta"

# Récupération des résultats BLAST
results = parse_blast_results(blast_results_path)

# Sélection de trois hits
selected_hits = results[1:4]

# Préparation du fichier FASTA
result = prepare_mafft_input(
    query_path,
    selected_hits,
    output_path
)
print(f"Fichier FASTA généré : {result}")

# Vérification des séquences
records = list(SeqIO.parse(result, "fasta"))
print(f"Nombre de séquences : {len(records)}")

for record in records:
    print(record.id, len(record.seq))
# Alignement multiple des séquences préparées
alignment_path = "Test_data/MAFFT/blast_alignment.fasta"
result_alignment = run_mafft(output_path, alignment_path)
print(f"Alignement enregistré : {result_alignment}")
alignment = AlignIO.read(result_alignment, "fasta")
print(f"Nombre de séquences alignées : {len(alignment)}")
print(f"Longueur de l'alignement : {alignment.get_alignment_length()}")