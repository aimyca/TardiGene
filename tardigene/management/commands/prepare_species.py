"""
Prepare one species for BLAST: genome, BLAST database, genes of interest,
and the genes of its NCBI annotation (gene list).

Launched in the background by the site when an import is validated (see
species_preparation.py); it can also be run by hand:

    python manage.py prepare_species --species "Ramazzottius varieornatus" --accession GCA_001949185.1
    python manage.py prepare_species --species "Hypsibius sp." --genome data/imports/files/genome.fna
    python manage.py prepare_species --species "Ramazzottius varieornatus" --accession GCA_001949185.1 --cds-only

Its progress is written in data/imports/preparation/<Species>.json.
"""

from io import StringIO
from pathlib import Path

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError

from tardigene import coding_sequences
from tardigene.bioinformatics.file_statistics import genome_statistics
from tardigene.gene_import import import_genes
from tardigene.genes_of_interest import genomes
from tardigene.models import Assembly
from tardigene.species_preparation import write_status


class Command(BaseCommand):
    help = "Télécharge ou reprend le génome d'une espèce, crée sa base BLAST et cherche ses gènes d'intérêt."

    def add_arguments(self, parser):
        parser.add_argument("--species", required=True, help="Nom scientifique de l'espèce.")
        parser.add_argument("--accession", help="Assemblage NCBI à télécharger (GCA_… ou GCF_…).")
        parser.add_argument("--genome", help="Génome déjà sur le disque (FASTA, .gz accepté).")
        parser.add_argument("--genes-only", action="store_true",
                            help="Importe seulement la liste des gènes (annotation NCBI), "
                                 "pour une espèce déjà prête pour le BLAST.")
        parser.add_argument("--cds-only", action="store_true",
                            help="Télécharge seulement les séquences codantes (ADN) des gènes déjà importés, "
                                 "sans réimporter la liste des gènes.")

    def handle(self, *args, **options):
        species = options["species"].strip()
        if not options["accession"] and not options["genome"]:
            raise CommandError("Indiquez --accession ou --genome.")

        if options["cds_only"]:
            if not options["accession"]:
                raise CommandError("--cds-only demande --accession.")
            self.stdout.write(self.import_coding_sequences(species, options["accession"]))
            return

        if options["genes_only"]:
            genes = self.import_annotated_genes(species, options["accession"])
            write_status(species, status="done", step=None, message=genes)
            self.stdout.write(genes)
            return

        try:
            genome = self.get_genome(species, options["accession"], options["genome"])
            self.build_blast_database(species, genome)
            found = self.detect_genes_of_interest(species)
        except Exception as error:
            message = str(error) or type(error).__name__
            write_status(species, status="failed", message=message)
            raise CommandError(message) from error

        # The gene list is a bonus: BLAST works even if it cannot be imported
        genes = self.import_annotated_genes(species, options["accession"])

        write_status(species, status="done", step=None,
                     message=" ".join(part for part in (f"{found} gène(s) d'intérêt détecté(s).", genes) if part))
        self.stdout.write(self.style.SUCCESS(f"{species} : prêt pour le BLAST. {genes}"))

    def get_genome(self, species, accession, genome_file):
        if genome_file:
            path = Path(genome_file)
            if not path.is_file():
                raise CommandError(f"Le génome importé est introuvable : {path.name}.")
            try:
                genome_statistics(path)  # stops on a file that is not a FASTA genome
            except ValueError as error:
                raise CommandError(str(error)) from error
            return path

        if not genomes.is_ncbi_accession(accession):
            raise CommandError(f"{accession} n'est pas un assemblage NCBI téléchargeable.")

        local = genomes.find_local_genome(species, accession)
        if local:
            return local

        write_status(species, step="download", percent=0, downloaded=0, total=None)
        try:
            genome_file = genomes.ncbi_genome_file(accession)
            self.stdout.write(f"Téléchargement de {genomes.format_size(genome_file['size'])}…")
            return genomes.download_ncbi_genome(
                species, genome_file, progress=self.download_progress(species, genome_file["size"]))
        except Exception as error:
            # The technical detail goes to the log, the page gets a short message
            self.stderr.write(f"Téléchargement impossible : {error}")
            raise CommandError("le génome n'a pas pu être téléchargé depuis NCBI "
                               "(NCBI injoignable ou fichier introuvable). Réessayez plus tard.") from error

    @staticmethod
    def download_progress(species, known_size):
        """Callback that writes the download progress, at most once per percent."""
        last_percent = -1

        def progress(downloaded, total):
            nonlocal last_percent
            total = total or known_size
            percent = min(int(downloaded * 100 / total), 100) if total else None
            if percent is None or percent != last_percent:
                last_percent = percent
                write_status(species, percent=percent, downloaded=downloaded, total=total)

        return progress

    def build_blast_database(self, species, genome):
        write_status(species, step="blast", percent=None)
        # build_blast_db reports its failures without raising: check the result
        call_command("build_blast_db", genome=str(genome), species=species, force=True,
                     stdout=self.stdout, stderr=self.stderr)
        if not genomes.has_blast_db(species):
            raise CommandError("la base BLAST n'a pas pu être créée (BLAST+ est-il installé ?).")

    def import_annotated_genes(self, species, accession):
        """Import the genes of the NCBI annotation; returns a sentence for the status."""
        if not accession:
            return ""
        write_status(species, step="genes", percent=None)
        try:
            genome_file = genomes.ncbi_genome_file(accession)
            gff, proteins = genomes.download_ncbi_annotation(species, genome_file)
            if gff is None:
                return "Annotation et protéines : non disponibles sur NCBI (génome non annoté)."
            assembly = Assembly.objects.get(id=accession)
            count = import_genes(assembly, gff, proteins)
            fill_annotation_statistics(assembly, count, proteins)
            message = f"Annotation trouvée et importée ({count} gènes)."
            if not proteins:
                return message + " Protéines : non disponibles sur NCBI."
            message += " Protéines trouvées et importées."
            # The DNA of the genes is a bonus too: the gene list stays if it fails
            return message + " " + self.import_coding_sequences(species, accession, genome_file)
        except Exception as error:
            self.stderr.write(f"Import de l'annotation impossible : {error}")
            return "L'annotation NCBI n'a pas pu être importée."

    def import_coding_sequences(self, species, accession, genome_file=None):
        """Download the DNA of the genes (NCBI CDS file) and index it; returns a sentence."""
        try:
            genome_file = genome_file or genomes.ncbi_genome_file(accession)
            cds = genomes.download_ncbi_cds(species, genome_file)
            if cds is None:
                return "Séquences ADN des gènes : non disponibles sur NCBI."
            _, proteins = genomes.download_ncbi_annotation(species, genome_file)
            kept, rejected = coding_sequences.build_index(
                cds, proteins, coding_sequences.index_path(species, accession))
            message = f"Séquences ADN des gènes importées ({kept} vérifiées par traduction"
            return message + (f", {rejected} écartées)." if rejected else ").")
        except Exception as error:
            self.stderr.write(f"Import des séquences ADN impossible : {error}")
            return "Les séquences ADN des gènes n'ont pas pu être importées."

    def detect_genes_of_interest(self, species):
        write_status(species, step="detection")
        call_command("detect_genes_of_interest", species=[genomes.blast_label(species)],
                     stdout=StringIO())

        from tardigene.genes_of_interest.results import load_detection_results
        results = load_detection_results() or {"species": {}}
        detected = results["species"].get(genomes.blast_label(species), {})
        return sum(1 for result in detected.values() if result.get("status") == "found")


def count_fasta_sequences(path):
    """Number of sequences in a FASTA file (.gz or not)."""
    import gzip
    opener = gzip.open if str(path).endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8", errors="replace") as handle:
        return sum(1 for line in handle if line.startswith(">"))


def fill_annotation_statistics(assembly, genes, proteins):
    """Fill genes / proteins / gene density when NCBI did not give them."""
    fields = []
    if assembly.genes is None and genes:
        assembly.genes = genes
        fields.append("genes")
    if assembly.proteins is None and proteins:
        assembly.proteins = count_fasta_sequences(proteins)
        fields.append("proteins")
    if assembly.gene_density is None and assembly.genes and assembly.genome_size:
        assembly.gene_density = round(assembly.genes / (assembly.genome_size / 1_000_000), 2)
        fields.append("gene_density")
    if fields:
        assembly.save(update_fields=fields)
