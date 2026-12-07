"""
Crée une base BLAST pour chaque génome de tardigrade téléchargé dans data/.

Les génomes sont rangés par web.py dans data/<Espece>/<Accession>/ :
    NCBI     : *_genomic.fna.gz
    Ensembl  : *.dna.toplevel.fa.gz (ou dna_sm)
    NGDC     : *genome*.fasta.gz
Chaque base est créée dans data/blast_db/<Espece>/genome, puis proposée
automatiquement dans la page « Analyse de séquences ».

Exemples :
    python manage.py build_blast_db             # tous les génomes de data/
    python manage.py build_blast_db --force     # recrée aussi les bases existantes
    python manage.py build_blast_db --genome data/genomes/mon_genome.fna.gz --species "Hypsibius exemplaris"
"""

import gzip
import shutil
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from tardigene.bioinformatics.blast_db import create_blast_db

# Fichiers de génome reconnus, par ordre de préférence
GENOME_PATTERNS = (
    "*_genomic.fna.gz", "*_genomic.fna",
    "*.dna.toplevel.fa.gz", "*.dna_sm.toplevel.fa.gz", "*.dna.toplevel.fa",
    "*genome*.fasta.gz", "*genome*.fasta", "*genome*.fa.gz",
    "*.fna.gz", "*.fna",
)

# Fichiers à ne jamais prendre pour un génome (CDS, ARN, protéines)
EXCLUDED_WORDS = ("_cds_from_genomic", "_rna_from_genomic", "_rna.", "_protein.",
                  ".pep.", ".cds.", ".cdna.", ".ncrna.")

# Dossiers de data/ qui ne sont pas des espèces
IGNORED_FOLDERS = {"blast_db", "genomes", "proteomes"}


def find_genome(folder):
    """Premier fichier de génome trouvé dans un dossier d'assemblage."""
    for pattern in GENOME_PATTERNS:
        for path in sorted(folder.glob(pattern)):
            name = path.name.lower()
            if not any(word in name for word in EXCLUDED_WORDS):
                return path
    return None


def decompress(path):
    """Décompresse un .gz à côté de l'original (BLAST ne lit pas les .gz)."""
    if path.suffix != ".gz":
        return path

    output = path.with_suffix("")
    if output.exists() and output.stat().st_mtime >= path.stat().st_mtime:
        return output

    with gzip.open(path, "rb") as source, open(output, "wb") as target:
        shutil.copyfileobj(source, target, length=1024 * 1024)
    return output


def blast_db_exists(prefix):
    folder = prefix.parent
    return any(folder.glob(prefix.name + ".nin")) or any(folder.glob(prefix.name + ".nal")) \
        or any(folder.glob(prefix.name + ".*.nin"))


class Command(BaseCommand):
    help = "Crée les bases BLAST des génomes de tardigrades téléchargés dans data/."

    def add_arguments(self, parser):
        parser.add_argument("--force", action="store_true",
                            help="Recrée les bases qui existent déjà.")
        parser.add_argument("--genome",
                            help="Chemin d'un génome précis (FASTA, .gz accepté).")
        parser.add_argument("--species",
                            help="Nom scientifique de l'espèce (obligatoire avec --genome).")

    def handle(self, *args, **options):
        if shutil.which("makeblastdb") is None:
            raise CommandError("makeblastdb est introuvable : installez BLAST+ et ajoutez-le au PATH.")

        base_dir = Path(settings.BASE_DIR)
        db_dirs = getattr(settings, "BLAST_DB_DIRS", None)
        output_root = Path(db_dirs[0]) if db_dirs else base_dir / "data" / "blast_db"

        # Liste des (dossier de l'espèce, génome) à traiter
        if options["genome"]:
            if not options["species"]:
                raise CommandError("Indiquez l'espèce avec --species \"Nom scientifique\".")
            genome = Path(options["genome"])
            if not genome.is_file():
                raise CommandError(f"Génome introuvable : {genome}")
            jobs = [(options["species"].strip().replace(" ", "_"), genome)]
        else:
            jobs = self._find_downloaded_genomes(base_dir / "data")

        if not jobs:
            self.stdout.write(self.style.WARNING(
                "Aucun génome trouvé dans data/<Espèce>/<Accession>/. "
                "Téléchargez d'abord des génomes, ou utilisez --genome et --species."
            ))
            return

        created = skipped = failed = 0

        for species_folder, genome in jobs:
            label = species_folder.replace("_", " ")
            prefix = output_root / species_folder / "genome"

            if blast_db_exists(prefix) and not options["force"]:
                self.stdout.write(f"[déjà prête] {label}")
                skipped += 1
                continue

            self.stdout.write(f"[création] {label} ← {genome.name}")
            try:
                fasta = decompress(genome)
                create_blast_db(fasta, prefix)
            except Exception as error:
                self.stdout.write(self.style.ERROR(f"   échec : {error}"))
                failed += 1
                continue

            self.stdout.write(self.style.SUCCESS(f"   base créée : {prefix}"))
            created += 1

        self.stdout.write(self.style.SUCCESS(
            f"\nTerminé : {created} créée(s), {skipped} déjà prête(s), {failed} échec(s)."
        ))

    def _find_downloaded_genomes(self, data_dir):
        """Parcourt data/<Espece>/<Accession>/ et garde un génome par espèce."""
        jobs = []
        if not data_dir.is_dir():
            return jobs

        for species_dir in sorted(p for p in data_dir.iterdir() if p.is_dir()):
            if species_dir.name in IGNORED_FOLDERS:
                continue

            # Un assemblage avec génome ; s'il y en a plusieurs, on prend le premier
            for assembly_dir in sorted(p for p in species_dir.iterdir() if p.is_dir()):
                genome = find_genome(assembly_dir)
                if genome:
                    jobs.append((species_dir.name, genome))
                    break
            else:
                self.stdout.write(f"[ignorée] {species_dir.name.replace('_', ' ')} : aucun génome trouvé")

        return jobs
