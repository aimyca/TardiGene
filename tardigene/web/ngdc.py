"""
NGDC-CNCB
"""

from urllib.parse import quote

from .common import _request_json, _normalize_assembly
from .config import *

def search_ngdc(accession=""):
    """Recherche NGDC à partir d'un identifiant d'assemblage GWH."""

    accession = accession.strip()

    if not accession:
        raise ValueError("L'accession GWH est obligatoire.")

    url = f"{NGDC_API}/assembly/{quote(accession, safe='')}"
    data = _request_json(url)

    files = {
        "fna": [data["ftpPathDna"]] if data.get("ftpPathDna") else [],
        "gff": [data["ftpPathGff"]] if data.get("ftpPathGff") else [],
        "faa": [data["ftpPathProtein"]] if data.get("ftpPathProtein") else []
    }

    assembly = _normalize_assembly(
        source="NGDC-CNCB",
        species=data.get("organism"),
        accession=data.get("assemblyAccession"),
        assembly_name=data.get("assemblyName"),
        assembly_level=data.get("assemblyLevel"),
        release_date=data.get("releaseTime"),
        bioproject=data.get("bioprojectAccession"),
        files=files,
        extra={
            "tax_id": data.get("taxId"),
            "biosample": data.get("biosampleAccession"),
            "genome_id": data.get("id"),
            "genome_representation": data.get("genomeRepresentation"),
            "ftpPathRna": data.get("ftpPathRna"),
            "ftpPathCds": data.get("ftpPathCds"),
            "ftpPathFeature": data.get("ftpPathFeature"),
            "submitter": data.get("submitterOrganization")
        }
    )

    return [assembly]

