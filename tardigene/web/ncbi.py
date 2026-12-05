"""
NCBI database querying
"""

import gzip
import ftplib

from urllib.parse import quote, urljoin

from .common import _request_json, _normalize_assembly 
from .config import *

def search_ncbi(species):
    """Recherche les assemblages NCBI à partir du nom scientifique."""

    species = species.strip()

    if not species:
        raise ValueError("Le nom de l'espèce est obligatoire.")

    url = (
        f"{NCBI_API}/genome/taxon/"
        f"{quote(species, safe='')}/dataset_report"
    )

    data = _request_json(url)
    results = []

    for report in data.get("reports", []):
        organism = report.get("organism", {})
        info = report.get("assembly_info", {})
        stats = report.get("assembly_stats", {})

        bioproject = info.get("bioproject_accession")

        if not bioproject:
            for item in info.get("bioproject_lineage", []):
                projects = item.get("bioprojects", [])

                if projects:
                    bioproject = projects[0].get("accession")
                    break

        assembly = _normalize_assembly(
            source="NCBI",
            species=organism.get("organism_name", species),
            accession=report.get("accession"),
            assembly_name=info.get("assembly_name"),
            assembly_level=info.get("assembly_level"),
            size=stats.get("total_sequence_length"),
            release_date=info.get("release_date"),
            bioproject=bioproject,
            extra={"raw_assembly_info": info}
        )

        results.append(assembly)

    return results


def _ncbi_ftp_path(accession, assembly_name):
    """Construit le chemin FTP d'un assemblage NCBI."""

    if not accession or not assembly_name:
        raise ValueError("Accession ou nom d'assemblage manquant.")

    prefix, number = accession.split("_", 1)
    number = number.split(".")[0]

    groups = [
        number[i:i + 3]
        for i in range(0, len(number), 3)
    ]

    return (
        "/genomes/all/"
        + prefix + "/"
        + "/".join(groups) + "/"
        + accession + "_" + assembly_name
    )


def _inspect_ncbi(assembly: dict):
    """Inspecte le répertoire FTP NCBI et identifie les fichiers."""

    accession = assembly["accession"]
    assembly_name = assembly["assembly_name"]
    path = _ncbi_ftp_path(accession, assembly_name)

    result = {
        "fna": [],
        "gff": [],
        "faa": [],
        "gbff": [],
        "feature_count": [],
        "feature_count_data": None
    }

    ftp = ftplib.FTP(
        "ftp.ncbi.nlm.nih.gov",
        timeout=FTP_TIMEOUT
    )

    try:
        ftp.login()
        ftp.cwd(path)
        names = ftp.nlst()

        expected_fna = (
            f"{accession}_{assembly_name}_genomic.fna.gz"
        )

        if expected_fna in names:
            result["fna"].append(expected_fna)

        suffixes = {
            "gff": "_genomic.gff.gz",
            "faa": "_protein.faa.gz",
            "gbff": "_genomic.gbff.gz"
        }

        for kind, suffix in suffixes.items():
            result[kind] = [
                name for name in names
                if name.endswith(suffix)
            ]

        result["feature_count"] = [
            name for name in names
            if name.endswith((
                "_feature_count.txt",
                "_feature_count.txt.gz"
            ))
        ]

        if result["feature_count"]:
            filename = result["feature_count"][0]
            buffer = bytearray()

            ftp.retrbinary("RETR " + filename, buffer.extend)
            content = bytes(buffer)

            if filename.endswith(".gz"):
                content = gzip.decompress(content)

            rows = []

            for line in content.decode("utf-8").splitlines():
                if not line or line.startswith("#"):
                    continue

                columns = line.split("\t")

                if (
                    len(columns) >= 7
                    and columns[0] == "gene"
                    and columns[1] == "protein_coding"
                    and columns[2] == accession
                ):
                    rows.append({
                        "unique_ids": columns[5],
                        "placements": columns[6],
                        "assembly_unit": columns[4]
                    })

            for row in rows:
                if row["assembly_unit"] in (
                    "all",
                    "Primary Assembly"
                ):
                    result["feature_count_data"] = row
                    break

            if result["feature_count_data"] is None and rows:
                result["feature_count_data"] = rows[0]

    finally:
        try:
            ftp.quit()
        except Exception:
            ftp.close()

    base = NCBI_FTP + path + "/"

    for kind in FILE_TYPES + ("gbff", "feature_count"):
        result[kind] = [
            urljoin(base, name)
            for name in result[kind]
        ]

    return result


