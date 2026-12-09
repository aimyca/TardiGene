from tardigene.bioinformatics.mafft import run_mafft

input_path = "Test_data/MAFFT/test_sequences.fasta"
output_path = "Test_data/MAFFT/test_alignment_python.fasta"

result = run_mafft(input_path, output_path)

print(f"Alignement enregistré dans : {result}")