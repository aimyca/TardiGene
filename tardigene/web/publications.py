"""
PubMed articles linked to a public genome assembly, found through NCBI.

The link is made by NCBI itself: first assembly -> PubMed, then, if the
assembly has no direct link, its BioProject(s) -> PubMed.
"""

import re

import requests

EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
DATASETS = "https://api.ncbi.nlm.nih.gov/datasets/v2/genome/accession/{}/dataset_report"
ACCESSION = re.compile(r"^GC[AF]_\d{9}\.\d+$")
HEADERS = {"User-Agent": "TardiGen (projet M2 bioinformatique, Universite de Bordeaux)"}
TIMEOUT = 10


def _get_json(url, params=None):
    response = requests.get(url, params=params, headers=HEADERS, timeout=TIMEOUT)
    response.raise_for_status()
    return response.json()


def _search_ids(database, term):
    data = _get_json(f"{EUTILS}/esearch.fcgi", {"db": database, "term": term, "retmode": "json"})
    return data.get("esearchresult", {}).get("idlist", [])


def _linked_pmids(database, ids):
    if not ids:
        return []
    data = _get_json(f"{EUTILS}/elink.fcgi",
                     {"dbfrom": database, "db": "pubmed", "id": ",".join(ids), "retmode": "json"})
    pmids = []
    for linkset in data.get("linksets", []):
        for linksetdb in linkset.get("linksetdbs", []):
            for pmid in linksetdb.get("links", []):
                if str(pmid) not in pmids:
                    pmids.append(str(pmid))
    return pmids


def _bioprojects(accession):
    data = _get_json(DATASETS.format(accession))
    projects = []
    for report in data.get("reports", []):
        for lineage in report.get("assembly_info", {}).get("bioproject_lineage", []):
            for project in lineage.get("bioprojects", []):
                if project.get("accession") and project["accession"] not in projects:
                    projects.append(project["accession"])
    return projects


def assembly_pmids(accession):
    """PMIDs of the articles linked to an NCBI assembly (GCA_/GCF_), [] if none."""
    accession = (accession or "").strip().upper()
    if not ACCESSION.match(accession):
        return []

    pmids = _linked_pmids("assembly", _search_ids("assembly", accession))
    if pmids:
        return pmids

    for project in _bioprojects(accession):
        pmids = _linked_pmids("bioproject", _search_ids("bioproject", project))
        if pmids:
            return pmids
    return []
