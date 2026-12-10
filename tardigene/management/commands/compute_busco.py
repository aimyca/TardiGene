"""
Compute the BUSCO completeness of the assemblies that do not have one yet.

BUSCO takes minutes to hours per genome, so it is never run during an import:
this command runs in the background.

    python manage.py compute_busco --dry-run
    python manage.py compute_busco --accession GCA_001949185.1
"""

import gzip
import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from tardigene.models import Assembly

GENOME_SUFFIXES = (".fna", ".fa", ".fasta", ".fna.gz", ".fa.gz", ".fasta.gz")
DATA_DIR = Path(settings.BASE_DIR) / "data"
BUSCO_DIR = DATA_DIR / "busco"


def find_genome(accession):
    """Return the downloaded genome FASTA of an assembly (in data/), or None."""
    for path in sorted(DATA_DIR.rglob(f"*{accession}*")):
        if path == BUSCO_DIR or BUSCO_DIR in path.parents:
            continue
        if path.is_file() and path.name.endswith(GENOME_SUFFIXES):
            return path
        if path.is_dir():
            for child in sorted(path.iterdir()):
                if child.is_file() and child.name.endswith(GENOME_SUFFIXES):
                    return child
    return None


def plain_fasta(genome, work_dir):
    """BUSCO needs an uncompressed FASTA: decompress .gz files into work_dir."""
    if genome.suffix != ".gz":
        return genome
    target = work_dir / genome.name[:-3]
    with gzip.open(genome, "rb") as source, open(target, "wb") as copy:
        shutil.copyfileobj(source, copy)
    return target


def read_completeness(out_dir):
    """Read the 'C:xx.x%' value (complete BUSCOs) from the short summary."""
    for summary in out_dir.rglob("short_summary*.txt"):
        match = re.search(r"C:\s*([\d.]+)%", summary.read_text())
        if match:
            return float(match.group(1))
    return None


class Command(BaseCommand):
    help = "Calcule le score BUSCO (% de gènes complets) des assemblages qui n'en ont pas."

    def add_arguments(self, parser):
        parser.add_argument("--accession", help="Un seul assemblage, ex. GCA_001949185.1")
        parser.add_argument("--lineage", default="metazoa_odb10", help="Jeu BUSCO (défaut : metazoa_odb10)")
        parser.add_argument("--cpu", type=int, default=4, help="Nombre de cœurs (défaut : 4)")
        parser.add_argument("--busco-cmd", default="conda run -n busco busco",
                            help="Commande qui lance BUSCO")
        parser.add_argument("--dry-run", action="store_true",
                            help="Affiche ce qui serait calculé, sans lancer BUSCO")

    def handle(self, *args, **options):
        if options["accession"]:
            assemblies = Assembly.objects.filter(id=options["accession"])
            if not assemblies.exists():
                raise CommandError(f"Assemblage {options['accession']} introuvable.")
        else:
            assemblies = Assembly.objects.filter(busco__isnull=True)
        assemblies = assemblies.select_related("species").order_by("genome_size")

        BUSCO_DIR.mkdir(parents=True, exist_ok=True)
        lock = BUSCO_DIR / ".running"
        if not options["dry_run"]:
            try:
                os.close(os.open(lock, os.O_CREAT | os.O_EXCL))
            except FileExistsError:
                raise CommandError("BUSCO tourne déjà. Si ce n'est pas le cas, supprimez data/busco/.running")
        try:
            for assembly in assemblies:
                self.process(assembly, options)
        finally:
            if not options["dry_run"]:
                lock.unlink(missing_ok=True)

    def process(self, assembly, options):
        name = f"{assembly.species.scientific_name} ({assembly.id})"
        genome = find_genome(assembly.id)
        if genome is None:
            self.stdout.write(self.style.WARNING(f"{name} : génome non téléchargé dans data/, ignoré."))
            return
        if options["dry_run"]:
            self.stdout.write(f"{name} : serait calculé à partir de {genome}")
            return

        work_dir = BUSCO_DIR / "tmp"
        work_dir.mkdir(exist_ok=True)
        fasta = plain_fasta(genome, work_dir)
        self.stdout.write(f"{name} : BUSCO en cours (peut prendre plusieurs heures)…")
        command = shlex.split(options["busco_cmd"]) + [
            "-i", str(fasta), "-m", "genome", "-l", options["lineage"],
            "-c", str(options["cpu"]), "-o", assembly.id, "--out_path", str(BUSCO_DIR),
            "--download_path", str(BUSCO_DIR / "downloads"), "-f",
        ]
        try:
            result = subprocess.run(command, capture_output=True, text=True)
        finally:
            if fasta != genome:
                fasta.unlink(missing_ok=True)

        completeness = read_completeness(BUSCO_DIR / assembly.id)
        if result.returncode != 0 or completeness is None:
            log = BUSCO_DIR / f"{assembly.id}.error.log"
            log.write_text(result.stdout + "\n" + result.stderr)
            self.stdout.write(self.style.ERROR(f"{name} : échec de BUSCO, voir {log}"))
            return

        # The model field is an integer: 92.6 % is stored as 93
        assembly.busco = round(completeness)
        assembly.save(update_fields=["busco"])
        self.stdout.write(self.style.SUCCESS(f"{name} : BUSCO complet = {completeness} %"))
