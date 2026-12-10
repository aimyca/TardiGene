"""
Show the statistics of an assembly, from NCBI and/or from files.

Nothing is written to the database. Examples:

    python manage.py compute_statistics --accession GCA_001949185.1
    python manage.py compute_statistics --genome genome.fna --annotation genes.gff3
    python manage.py compute_statistics --accession GCA_001949185.1 --proteins proteins.faa
"""

from django.core.management.base import BaseCommand, CommandError

from tardigene.bioinformatics.file_statistics import LABELS, collect_statistics


class Command(BaseCommand):
    help = ("Affiche les statistiques d'un assemblage : lues sur NCBI, "
            "sinon calculées à partir des fichiers (rien n'est enregistré).")

    def add_arguments(self, parser):
        parser.add_argument("--accession", help="Numéro d'assemblage NCBI (GCA_… ou GCF_…)")
        parser.add_argument("--genome", help="Génome au format FASTA (.fna, .fa, .fasta, .gz)")
        parser.add_argument("--annotation", help="Annotations au format GFF3 ou GTF")
        parser.add_argument("--proteins", help="Protéines au format FASTA (.faa, .fa, .fasta)")

    def handle(self, *args, **options):
        if not any(options[key] for key in ("accession", "genome", "annotation", "proteins")):
            raise CommandError("Indiquez au moins --accession, --genome, --annotation ou --proteins.")

        result = collect_statistics(
            accession=options["accession"],
            genome=options["genome"],
            annotation=options["annotation"],
            proteins=options["proteins"],
        )

        width = max(len(label) for label in LABELS.values())
        for field, label in LABELS.items():
            value = result.get(field)
            if value is None:
                shown = "—"
            elif isinstance(value, float):
                shown = f"{value:,.1f}".replace(",", " ")
            else:
                shown = f"{value:,}".replace(",", " ")
            source = result["sources"].get(field, "")
            self.stdout.write(f"{label:<{width}}  {shown:>14}  {source}")

        if result["assembly_level"]:
            self.stdout.write(f"{'Niveau d’assemblage':<{width}}  {result['assembly_level']:>14}  NCBI")

        for error in result["errors"]:
            self.stderr.write(self.style.WARNING(error))
