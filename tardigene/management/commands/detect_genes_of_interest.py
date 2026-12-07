"""
Search the genes of interest in every TardiGen genome that has a BLAST database.

For each species found by list_blast_databases() (data/blast_db/<Species>/genome),
the reference proteins (reference_proteins.fasta) are searched with tblastn,
and the best homologue of each gene is written to
data/genes_of_interest_detection.json (regenerable, not tracked by git).
The thresholds are described in tardigene/genes_of_interest/detection.py.

Examples:
    python manage.py detect_genes_of_interest
    python manage.py detect_genes_of_interest --species "Hypsibius exemplaris"
    python manage.py detect_genes_of_interest --threads 4
"""

import hashlib
import json
import os
import shutil
from datetime import datetime, timezone

from Bio import SeqIO
from django.core.management.base import BaseCommand, CommandError

from tardigene.bioinformatics.analysis import list_blast_databases
from tardigene.genes_of_interest import detection
from tardigene.genes_of_interest.catalog import GENES_OF_INTEREST, REFERENCE_FASTA
from tardigene.genes_of_interest.results import load_detection_results, results_path


def reference_fasta_sha256():
    """Fingerprint of the reference proteins: the detection is outdated when it changes."""
    return hashlib.sha256(REFERENCE_FASTA.read_bytes()).hexdigest()


class Command(BaseCommand):
    help = "Recherche les gènes d'intérêt (tblastn) dans les génomes ayant une base BLAST."

    def add_arguments(self, parser):
        parser.add_argument("--species", action="append",
                            help="Nom scientifique d'une espèce (répétable). "
                                 "Les résultats des autres espèces sont conservés.")
        parser.add_argument("--evalue", type=float, default=detection.EVALUE,
                            help=f"E-value maximale (par défaut : {detection.EVALUE}).")
        parser.add_argument("--threads", type=int, default=2,
                            help="Nombre de threads pour tblastn (par défaut : 2).")

    def handle(self, *args, **options):
        if shutil.which("tblastn") is None:
            raise CommandError("tblastn est introuvable : installez BLAST+ et ajoutez-le au PATH.")
        if not REFERENCE_FASTA.is_file():
            raise CommandError(f"{REFERENCE_FASTA} est introuvable : "
                               "lancez d'abord python manage.py fetch_genes_of_interest.")

        self._check_reference_fasta()

        databases = list_blast_databases()
        if options["species"]:
            unknown = [name for name in options["species"] if name not in databases]
            if unknown:
                raise CommandError("Pas de base BLAST pour : " + ", ".join(unknown)
                                   + ". Bases disponibles : " + (", ".join(databases) or "aucune") + ".")
            databases = {name: databases[name] for name in options["species"]}

        if not databases:
            raise CommandError("Aucune base BLAST trouvée : lancez d'abord python manage.py build_blast_db.")

        # With --species, the other species keep their previous results
        previous = load_detection_results() if options["species"] else None
        species_results = dict(previous["species"]) if previous else {}
        species_info = dict(previous.get("species_info", {})) if previous else {}
        reference_hash = reference_fasta_sha256()

        for species, db_prefix in databases.items():
            self.stdout.write(f"[tblastn] {species}")
            try:
                results = detection.detect_in_genome(REFERENCE_FASTA, db_prefix, GENES_OF_INTEREST,
                                                     evalue=options["evalue"], threads=options["threads"])
            except RuntimeError as error:
                self.stdout.write(self.style.ERROR(f"   échec : {error}"))
                continue

            species_results[species] = results
            # Used by update_species_data to know whether the detection is up to date
            species_info[species] = {
                "detected_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "reference_sha256": reference_hash,
            }
            for gene in GENES_OF_INTEREST:
                self.stdout.write("   " + self._describe(gene.name, results[gene.slug]))

        output = {
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "thresholds": dict(detection.thresholds(), evalue=options["evalue"]),
            "species": species_results,
            "species_info": species_info,
        }
        self._write_json(output)
        self.stdout.write(self.style.SUCCESS(f"\nRésultats enregistrés dans {results_path()}"))

    def _check_reference_fasta(self):
        """Warn if the FASTA does not match the catalogue (catalogue edited without re-fetching)."""
        in_fasta = {detection.reference_accession(record.id)[0]
                    for record in SeqIO.parse(str(REFERENCE_FASTA), "fasta")}
        missing = [accession for gene in GENES_OF_INTEREST
                   for accession in gene.uniprot_accessions if accession not in in_fasta]
        if missing:
            self.stdout.write(self.style.WARNING(
                "Séquences absentes du FASTA de référence : " + ", ".join(missing)
                + ". Relancez python manage.py fetch_genes_of_interest."
            ))

    @staticmethod
    def _describe(name, result):
        if result["status"] == "found":
            hit = result["best_hit"]
            return (f"{name} : détecté ({hit['reference_name']}, e-value {hit['evalue']:.1e}, "
                    f"{hit['identity']} % id., couverture {hit['coverage']} %, {result['loci']} locus)")
        if result["status"] == "no_reference":
            return f"{name} : pas de séquence de référence"
        return f"{name} : non détecté"

    @staticmethod
    def _write_json(data):
        """Write to a temporary file first, so that a page never reads a half-written file."""
        path = results_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(path.name + ".tmp")
        with open(temporary, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
        os.replace(temporary, path)
