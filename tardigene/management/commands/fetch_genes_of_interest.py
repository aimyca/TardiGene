"""
Download the reference proteins of the genes of interest from UniProt,
with the UniProt "Function" annotation used as the role shown on the site.

Two files are written, both tracked by git (other members get them with
`git pull`, without downloading):
    tardigene/genes_of_interest/reference_proteins.fasta   sequences
    tardigene/genes_of_interest/reference_functions.json   UniProt "Function" text per gene
Run this command again only when the catalogue (catalog.py) changes, or to
refresh the UniProt annotations.

Examples:
    python manage.py fetch_genes_of_interest
    python manage.py fetch_genes_of_interest --output /tmp/reference.fasta --functions-output /tmp/functions.json
"""

import json
from io import StringIO
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from Bio import SeqIO
from django.core.management.base import BaseCommand, CommandError

from tardigene.genes_of_interest.catalog import (
    GENES_OF_INTEREST, REFERENCE_FASTA, REFERENCE_FUNCTIONS, all_reference_accessions,
)

UNIPROT_STREAM_URL = "https://rest.uniprot.org/uniprotkb/stream"
TIMEOUT = 60  # seconds


def uniprot_accession(record_id):
    """'sp|P0DOW4|DSUP_RAMVA' -> 'P0DOW4'."""
    parts = record_id.split("|")
    return parts[1] if len(parts) >= 3 else record_id


def _uniprot_stream(accessions, **params):
    query = " OR ".join(f"accession:{accession}" for accession in accessions)
    url = UNIPROT_STREAM_URL + "?" + urlencode(dict(params, query=query))
    request = Request(url, headers={"User-Agent": "TardiGen/1.0"})

    with urlopen(request, timeout=TIMEOUT) as response:
        return response.read().decode("utf-8")


def download_fasta(accessions):
    """Return the UniProt FASTA text of the given accessions."""
    return _uniprot_stream(accessions, format="fasta")


def download_functions(accessions):
    """Return {accession: UniProt "Function" text} (accessions without one are left out)."""
    data = json.loads(_uniprot_stream(accessions, format="json", fields="accession,cc_function"))
    functions = {}

    for entry in data.get("results", []):
        texts = [text.get("value", "").strip()
                 for comment in entry.get("comments", [])
                 if comment.get("commentType") == "FUNCTION"
                 for text in comment.get("texts", [])]
        texts = [text for text in texts if text]
        if texts:
            functions[entry["primaryAccession"]] = " ".join(texts)

    return functions


def functions_by_gene(functions):
    """
    Role of each gene: the "Function" text of the first accession of the
    catalogue that has one (proteins of the same family share the same text).
    """
    genes = {}
    for gene in GENES_OF_INTEREST:
        for accession in gene.uniprot_accessions:
            if accession in functions:
                genes[gene.slug] = {"accession": accession, "function": functions[accession]}
                break
    return genes


class Command(BaseCommand):
    help = ("Télécharge depuis UniProt les protéines de référence des gènes d'intérêt "
            "et leur fonction (rôle affiché sur le site).")

    def add_arguments(self, parser):
        parser.add_argument("--output", default=str(REFERENCE_FASTA),
                            help="Fichier FASTA de sortie (par défaut : le fichier suivi par git).")
        parser.add_argument("--functions-output", default=str(REFERENCE_FUNCTIONS),
                            help="Fichier JSON des fonctions UniProt (par défaut : le fichier suivi par git).")

    def handle(self, *args, **options):
        accessions = all_reference_accessions()
        if not accessions:
            raise CommandError("Aucune accession UniProt dans le catalogue.")

        # Both downloads must succeed before anything is written
        self.stdout.write(f"Téléchargement de {len(accessions)} protéine(s) depuis UniProt…")
        try:
            fasta_text = download_fasta(accessions)
            functions = download_functions(accessions)
        except HTTPError as error:
            raise CommandError(f"UniProt a répondu avec l'erreur HTTP {error.code}.") from error
        except (URLError, TimeoutError, OSError) as error:
            raise CommandError(f"UniProt est injoignable : {error}") from error
        except ValueError as error:
            raise CommandError(f"Réponse UniProt illisible : {error}") from error

        records = {uniprot_accession(record.id): record
                   for record in SeqIO.parse(StringIO(fasta_text), "fasta")}

        missing = [accession for accession in accessions if accession not in records]
        if missing:
            raise CommandError("Accession(s) absente(s) de la réponse UniProt : "
                               + ", ".join(missing) + ". Aucun fichier n'a été modifié.")

        self._write_fasta(Path(options["output"]), records)
        genes = functions_by_gene(functions)
        self._write_functions(Path(options["functions_output"]), genes)

        for gene in GENES_OF_INTEREST:
            role = (f"fonction UniProt de {genes[gene.slug]['accession']}"
                    if gene.slug in genes else "pas de fonction UniProt")
            self.stdout.write(f"  {gene.name} : {len(gene.uniprot_accessions)} séquence(s), {role}")

        self.stdout.write(self.style.SUCCESS(
            f"\n{len(accessions)} séquence(s) enregistrée(s) dans {options['output']}"
            f"\n{len(genes)} fonction(s) enregistrée(s) dans {options['functions_output']}"
        ))

    @staticmethod
    def _write_fasta(output, records):
        # Same order as the catalogue, so that the tracked file only changes
        # when the catalogue or the UniProt sequences change
        output.parent.mkdir(parents=True, exist_ok=True)
        with open(output, "w", encoding="utf-8") as handle:
            for accession in all_reference_accessions():
                record = records[accession]
                sequence = str(record.seq)
                handle.write(f">{record.description}\n")
                for start in range(0, len(sequence), 60):
                    handle.write(sequence[start:start + 60] + "\n")

    @staticmethod
    def _write_functions(output, genes):
        # No date in the file: it only changes when UniProt or the catalogue change
        output.parent.mkdir(parents=True, exist_ok=True)
        data = {"source": "UniProt", "genes": genes}
        with open(output, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
