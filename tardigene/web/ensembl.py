"""
Ensembl Metazoa
"""

import re
import requests

from urllib.parse import quote, urljoin
from .common import _normalize_assembly, _request_json
from .config import *

def search_ensembl(species=""):
    """Recherche une espèce dans Ensembl Metazoa."""

    species = species.strip()

    if not species:
        raise ValueError("Le nom de l'espèce est obligatoire.")

    data = _request_json(
        f"{ENSEMBL_API}/info/species",
        params={"division": "EnsemblMetazoa"}
    )

    wanted = species.lower().replace(" ", "_")
    matches = []

    for item in data.get("species", []):
        name = item.get("name", "").lower()
        aliases = [
            alias.lower()
            for alias in item.get("aliases", [])
        ]

        if (
            name == wanted
            or name.startswith(wanted + "_")
            or species.lower() in aliases
        ):
            matches.append(item)

    results = []

    for item in matches:
        name = item.get("name")

        assembly_data = _request_json(
            f"{ENSEMBL_API}/info/assembly/{quote(name, safe='')}"
        )

        files, file_errors = _ensembl_file_urls(name)

        assembly = _normalize_assembly(
            source="Ensembl Metazoa",
            species=item.get("display_name", name),
            accession=(
                assembly_data.get("assembly_accession") or name
            ),
            assembly_name=assembly_data.get("assembly_name"),
            assembly_level=assembly_data.get("assembly_level"),
            release_date=assembly_data.get("assembly_date"),
            files=files,
            extra={
                "ensembl_species": name,
                "taxonomy_id": item.get("taxon_id"),
                "division": item.get("division"),
                "assembly_raw": assembly_data,
                "file_errors": file_errors
            }
        )

        results.append(assembly)

    return results


def _ensembl_file_urls(species):
    """Récupère les liens FASTA et GFF3 disponibles sur Ensembl."""

    species = quote(species, safe="_")

    directories = {
        "fna": f"{ENSEMBL_FTP}/fasta/{species}/dna/",
        "faa": f"{ENSEMBL_FTP}/fasta/{species}/pep/",
        "gff": f"{ENSEMBL_FTP}/gff3/{species}/"
    }

    files = {kind: [] for kind in FILE_TYPES}
    errors = {}

    for kind, directory in directories.items():
        try:
            response = requests.get(
                directory,
                headers=HEADERS,
                timeout=30
            )
            response.raise_for_status()

            names = re.findall(
                r'href="([^"]+)"',
                response.text,
                flags=re.IGNORECASE
            )

            for name in names:
                lower = name.lower()

                if kind == "fna" and (
                    "dna.toplevel.fa.gz" in lower
                    or "dna_sm.toplevel.fa.gz" in lower
                ):
                    files[kind].append(urljoin(directory, name))

                elif kind == "faa" and lower.endswith(".pep.all.fa.gz"):
                    files[kind].append(urljoin(directory, name))

                elif kind == "gff" and lower.endswith(".gff3.gz"):
                    files[kind].append(urljoin(directory, name))

        except requests.RequestException as error:
            errors[kind] = str(error)
            print(f"Erreur lors de l'inspection {kind.upper()} : {error}")

    return files, errors

