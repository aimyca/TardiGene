"""
Bring every TardiGen species up to date in one command:

    1. genome      downloaded from NCBI if it is not already in data/
    2. BLAST base  created with build_blast_db
    3. detection   of the genes of interest with detect_genes_of_interest
    4. DNA         of the annotated genes (NCBI CDS file), shown on the gene pages

A step that is already done is skipped (--force redoes everything). If one
species fails, the others are still processed and a summary is printed at the
end. The size of each genome to download is shown first; above --max-size, a
confirmation is asked (or --yes).

Examples:
    python manage.py update_species_data                      # every species of the database
    python manage.py update_species_data --dry-run            # only show what would be done
    python manage.py update_species_data --species "Ramazzottius varieornatus"
    python manage.py update_species_data --accession GCA_001949185.1
    python manage.py update_species_data --add NCBI GCA_001949185.1 --name "Ramazzottius varieornatus"
"""

import sys
from datetime import datetime
from io import StringIO

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError

from tardigene import coding_sequences
from tardigene.genes_of_interest import genomes
from tardigene.genes_of_interest.results import load_detection_results
from tardigene.management.commands.detect_genes_of_interest import reference_fasta_sha256
from tardigene.models import Assembly, Record

DEFAULT_MAX_SIZE = 200  # Mo (compressed genome)


class StepError(Exception):
    """A step failed for one species: the other species go on."""


class Command(BaseCommand):
    help = ("Télécharge les génomes manquants, crée les bases BLAST et lance la détection "
            "des gènes d'intérêt pour chaque espèce de TardiGen.")

    def add_arguments(self, parser):
        parser.add_argument("--species", action="append",
                            help="Nom scientifique d'une espèce de la base (répétable).")
        parser.add_argument("--accession", action="append",
                            help="Accession d'un assemblage de la base (répétable).")
        parser.add_argument("--add", nargs=2, metavar=("SOURCE", "IDENTIFIANT"),
                            help="Ajoute d'abord une nouvelle espèce avec add_species "
                                 "(SOURCE : NCBI, NGDC ou ENSEMBL), puis lance les 3 étapes.")
        parser.add_argument("--name", default="",
                            help="Nom scientifique de la nouvelle espèce (avec --add).")
        parser.add_argument("--force", action="store_true",
                            help="Refait tout : téléchargement, base BLAST et détection.")
        parser.add_argument("--dry-run", action="store_true",
                            help="Affiche seulement ce qui serait fait.")
        parser.add_argument("--yes", action="store_true",
                            help="Télécharge sans confirmation, même au-delà de --max-size.")
        parser.add_argument("--max-size", type=int, default=DEFAULT_MAX_SIZE,
                            help=f"Taille (Mo, compressé) au-delà de laquelle une confirmation "
                                 f"est demandée (par défaut : {DEFAULT_MAX_SIZE}).")
        parser.add_argument("--threads", type=int, default=2,
                            help="Threads pour tblastn (par défaut : 2).")

    # ------------------------------------------------------------------
    # Main
    # ------------------------------------------------------------------

    def handle(self, *args, **options):
        self.options = options

        if options["add"] and options["dry_run"]:
            raise CommandError("--add ajoute une espèce à la base : il est incompatible avec --dry-run.")

        jobs = self._select_jobs()
        if not jobs:
            raise CommandError("Aucune espèce à traiter.")

        self._plan_downloads(jobs)
        if options["dry_run"]:
            self._print_summary(jobs, title="Ce qui serait fait (--dry-run)")
            return

        for job in jobs:
            self.stdout.write(self.style.MIGRATE_HEADING(f"\n== {job['species']}"))
            try:
                self._process(job)
            except StepError as error:
                job["error"] = str(error)
                self.stdout.write(self.style.ERROR(f"   échec : {error}"))
            except Exception as error:  # an unexpected error must not stop the other species
                job["error"] = f"{type(error).__name__} : {error}"
                self.stdout.write(self.style.ERROR(f"   échec : {job['error']}"))

        self._print_summary(jobs)
        failed = [job for job in jobs if job.get("error")]
        if failed:
            raise CommandError(f"{len(failed)} espèce(s) en échec sur {len(jobs)}.")

    # ------------------------------------------------------------------
    # Which species / assemblies
    # ------------------------------------------------------------------

    def _select_jobs(self):
        options = self.options

        if options["add"]:
            from tardigene.bioinformatics.comparison_pipeline import add_species

            source, identifier = options["add"]
            source = source.upper()
            if source not in ("NCBI", "NGDC", "ENSEMBL"):
                raise CommandError("SOURCE doit être NCBI, NGDC ou ENSEMBL.")
            try:
                assembly = add_species(source, identifier, species_name=options["name"])
            except Exception as error:
                raise CommandError(f"Impossible d'ajouter l'espèce : {error}") from error
            self.stdout.write(self.style.SUCCESS(
                f"Espèce ajoutée : {assembly.species.scientific_name} ({assembly.id})"))
            return [self._new_job(assembly.species, assembly)]

        jobs = []
        if options["accession"]:
            for accession in options["accession"]:
                assembly = Assembly.objects.select_related("species").filter(id=accession).first()
                if assembly is None:
                    raise CommandError(f"Assemblage inconnu dans la base : {accession}")
                jobs.append(self._new_job(assembly.species, assembly))

        if options["species"]:
            for name in options["species"]:
                record = Record.objects.filter(scientific_name=name).order_by("pk").first()
                if record is None:
                    raise CommandError(f"Espèce inconnue dans la base : {name}")
                jobs.append(self._new_job(record, self._choose_assembly(record)))

        if not options["accession"] and not options["species"]:
            # Every species of the database (once, even if two records share a name)
            seen = set()
            for record in Record.objects.order_by("scientific_name", "pk"):
                if record.scientific_name not in seen:
                    seen.add(record.scientific_name)
                    jobs.append(self._new_job(record, self._choose_assembly(record)))

        return jobs

    @staticmethod
    def _choose_assembly(record):
        """Assembly whose genome is already on disk, otherwise the first NCBI accession."""
        assemblies = [a for a in record.assemblies.order_by("id") if genomes.is_ncbi_accession(a.id)]
        for assembly in assemblies:
            if genomes.find_local_genome(record.scientific_name, assembly.id):
                return assembly
        return assemblies[0] if assemblies else None

    @staticmethod
    def _new_job(record, assembly):
        return {"species": record.scientific_name, "accession": assembly.id if assembly else None,
                "genome": "", "blast": "", "detection": "", "download": None, "error": None}

    # ------------------------------------------------------------------
    # Downloads: sizes first, confirmation for large genomes
    # ------------------------------------------------------------------

    def _needs_download(self, job):
        force = self.options["force"]
        if genomes.has_blast_db(job["species"]) and not force:
            return False
        if job["accession"] is None:
            return False
        if not force and genomes.find_local_genome(job["species"], job["accession"]):
            return False
        return True

    def _plan_downloads(self, jobs):
        to_download = []
        for job in jobs:
            if not self._needs_download(job):
                continue
            if not genomes.is_ncbi_accession(job["accession"]):
                continue  # reported as a failure in _process
            try:
                job["download"] = genomes.ncbi_genome_file(job["accession"])
                to_download.append(job)
            except Exception as error:
                job["error"] = f"NCBI ne donne pas le génome : {error}"

        if not to_download:
            self.stdout.write("Aucun génome à télécharger.")
            return

        total = sum(job["download"]["size"] or 0 for job in to_download)
        self.stdout.write("Génomes à télécharger (fichiers compressés) :")
        for job in to_download:
            self.stdout.write(f"  - {job['species']} ({job['accession']}) : "
                              f"{genomes.format_size(job['download']['size'])}")
        self.stdout.write(f"  Total : {genomes.format_size(total)}")

        if self.options["dry_run"] or self.options["yes"]:
            return

        limit = self.options["max_size"] * 1024 * 1024
        for job in to_download:
            size = job["download"]["size"]
            if size is None or size <= limit:
                continue
            question = (f"Le génome de {job['species']} fait {genomes.format_size(size)} "
                        f"(> {self.options['max_size']} Mo). Le télécharger ? [o/N] ")
            if not self._confirm(question):
                job["download"] = None
                job["skipped"] = (f"ignorée : génome de {genomes.format_size(size)} non téléchargé "
                                  f"(relancer avec --yes ou --max-size)")

    def _confirm(self, question):
        if not self._stdin_is_terminal():
            self.stdout.write(question + "non (pas de terminal interactif)")
            return False
        return input(question).strip().lower() in ("o", "oui", "y", "yes")

    @staticmethod
    def _stdin_is_terminal():
        return sys.stdin.isatty()

    # ------------------------------------------------------------------
    # The three steps of one species
    # ------------------------------------------------------------------

    def _process(self, job):
        if job.get("error"):
            raise StepError(job["error"])
        if job.get("skipped"):
            job["genome"] = job["skipped"]
            self.stdout.write("   " + job["skipped"])
            return

        species, force = job["species"], self.options["force"]
        db_ready = genomes.has_blast_db(species) and not force

        # 1. Genome
        genome_path = None
        if db_ready:
            job["genome"] = "inutile (base BLAST déjà prête)"
        else:
            if job["accession"] is None:
                raise StepError("aucun assemblage NCBI (GCA_/GCF_) enregistré pour cette espèce")
            if not force:
                genome_path = genomes.find_local_genome(species, job["accession"])
            if genome_path:
                job["genome"] = "déjà présent"
            elif job["download"]:
                if force:
                    genomes.remove_downloaded_genome(species, job["accession"])
                self.stdout.write(f"   téléchargement de {genomes.format_size(job['download']['size'])}…")
                try:
                    genome_path = genomes.download_ncbi_genome(species, job["download"])
                except Exception as error:
                    raise StepError(f"téléchargement du génome : {error}") from error
                job["genome"] = f"téléchargé ({genomes.format_size(job['download']['size'])})"
            else:
                raise StepError(f"génome absent de data/ et {job['accession']} n'est pas "
                                "une accession NCBI téléchargeable")
        self.stdout.write(f"   génome : {job['genome']}")

        # 2. BLAST database (build_blast_db prints its failures without raising: check afterwards)
        if db_ready:
            job["blast"] = "déjà prête"
        else:
            call_command("build_blast_db", genome=str(genome_path), species=species, force=True,
                         stdout=self.stdout, stderr=self.stderr)
            if not genomes.has_blast_db(species):
                raise StepError("la base BLAST n'a pas pu être créée (voir le message de build_blast_db)")
            job["blast"] = "créée"
        self.stdout.write(f"   base BLAST : {job['blast']}")

        # 3. Detection of the genes of interest
        if not force and self._detection_up_to_date(species):
            job["detection"] = "à jour"
        else:
            output = StringIO()
            try:
                call_command("detect_genes_of_interest", species=[genomes.blast_label(species)],
                             threads=self.options["threads"], stdout=output)
            except CommandError as error:
                raise StepError(f"détection : {error}") from error
            job["detection"] = "lancée" + self._detected_genes(species)
        self.stdout.write(f"   détection : {job['detection']}")

        # 4. DNA of the annotated genes
        accession = job["accession"]
        if not genomes.is_ncbi_accession(accession):
            job["cds"] = "sans objet"
        elif coding_sequences.index_path(species, accession).is_file() and not force:
            job["cds"] = "déjà présent"
        else:
            try:
                result = coding_sequences.import_coding_sequences(species, accession)
                job["cds"] = "non disponible sur NCBI" if result is None else f"{result[0]} séquences"
            except Exception as error:
                job["cds"] = f"échec ({error})"
        self.stdout.write(f"   séquences ADN : {job['cds']}")

    @staticmethod
    def _detection_up_to_date(species):
        """Detection done after the BLAST database was built, with the current reference proteins."""
        results = load_detection_results()
        label = genomes.blast_label(species)
        if not results or label not in results["species"]:
            return False

        info = results.get("species_info", {}).get(label, {})
        if info.get("reference_sha256") != reference_fasta_sha256() or not info.get("detected_at"):
            return False

        prefix = genomes.blast_prefix(species)
        db_files = list(prefix.parent.glob(prefix.name + ".*"))
        if not db_files:
            return False
        # detected_at is stored to the second: compare at the same precision
        db_time = int(max(path.stat().st_mtime for path in db_files))
        try:
            detected = datetime.fromisoformat(info["detected_at"]).timestamp()
        except ValueError:
            return False
        return detected >= db_time

    @staticmethod
    def _detected_genes(species):
        results = load_detection_results() or {"species": {}}
        found = [slug for slug, result in results["species"].get(genomes.blast_label(species), {}).items()
                 if result.get("status") == "found"]
        return f" ({len(found)} gène(s) d'intérêt détecté(s))"

    # ------------------------------------------------------------------
    # Summary
    # ------------------------------------------------------------------

    def _print_summary(self, jobs, title="Résumé"):
        self.stdout.write(self.style.MIGRATE_HEADING(f"\n{title}"))
        for job in jobs:
            name = f"{job['species']} ({job['accession'] or 'sans assemblage NCBI'})"
            if self.options["dry_run"]:
                self.stdout.write(f"  {name} : {self._dry_run_line(job)}")
                continue
            if job.get("error"):
                done = ", ".join(f"{label} {value}" for label, value in
                                 (("génome", job["genome"]), ("BLAST", job["blast"])) if value)
                line = f"ÉCHEC — {job['error']}" + (f" (déjà fait : {done})" if done else "")
                self.stdout.write(self.style.ERROR(f"  ✗ {name} : {line}"))
            elif job.get("skipped"):
                self.stdout.write(self.style.WARNING(f"  – {name} : {job['skipped']}"))
            else:
                self.stdout.write(self.style.SUCCESS(
                    f"  ✓ {name} : génome {job['genome']} · base BLAST {job['blast']} · "
                    f"détection {job['detection']} · ADN {job.get('cds', '—')}"))

    def _dry_run_line(self, job):
        if job.get("error"):
            return f"échec prévu — {job['error']}"
        species = job["species"]
        steps = []
        if genomes.has_blast_db(species) and not self.options["force"]:
            steps.append("base BLAST déjà prête")
        elif job["download"]:
            steps.append(f"télécharger le génome ({genomes.format_size(job['download']['size'])})")
            steps.append("créer la base BLAST")
        elif job["accession"] and genomes.find_local_genome(species, job["accession"]):
            steps.append("génome déjà présent, créer la base BLAST")
        else:
            steps.append("aucun génome disponible")
        if self.options["force"] or not self._detection_up_to_date(species):
            steps.append("lancer la détection")
        else:
            steps.append("détection à jour")
        accession = job["accession"]
        if genomes.is_ncbi_accession(accession) and (
                self.options["force"] or not coding_sequences.index_path(species, accession).is_file()):
            steps.append("télécharger l'ADN des gènes")
        return " · ".join(steps)
