"""
Genome files of the TardiGen species: where they are, and how to download them.

Downloads reuse tardigene/web (same folder layout as the web search page):
    data/<Species>/<Accession>/<accession>_<assembly>_genomic.fna.gz
    data/<Species>/<Accession>/metadata.json
The genome URL is built from the NCBI Datasets report (assembly name) and the
NCBI FTP path, served over HTTPS.
"""

import re
from pathlib import Path

import requests
from django.conf import settings

from tardigene.management.commands.build_blast_db import EXCLUDED_WORDS, blast_db_exists, find_genome
from tardigene.web.common import _download_files, _normalize_assembly, _request_json
from tardigene.web.config import HEADERS, NCBI_API, NCBI_FTP, TIMEOUT
from tardigene.web.ncbi import _ncbi_ftp_path
from tardigene.web.web import save_metadata

NCBI_ACCESSION = re.compile(r"^GC[AF]_\d{9}\.\d+$")


def data_dir():
    return Path(settings.BASE_DIR) / "data"


def blast_root():
    db_dirs = getattr(settings, "BLAST_DB_DIRS", None)
    return Path(db_dirs[0]) if db_dirs else data_dir() / "blast_db"


def safe_folder(name):
    """Folder name used by tardigene/web: 'Hypsibius exemplaris' -> 'Hypsibius_exemplaris'."""
    return re.sub(r"[^A-Za-z0-9_.-]", "_", name.replace(" ", "_"))


def blast_label(species_name):
    """Name under which list_blast_databases() shows the species' BLAST database."""
    return safe_folder(species_name).replace("_", " ")


def blast_prefix(species_name):
    return blast_root() / safe_folder(species_name) / "genome"


def has_blast_db(species_name):
    return blast_db_exists(blast_prefix(species_name))


def is_ncbi_accession(accession):
    return bool(NCBI_ACCESSION.match(accession or ""))


def download_folder(species_name, accession):
    return data_dir() / safe_folder(species_name) / safe_folder(accession)


def find_local_genome(species_name, accession):
    """
    Genome already on disk for this assembly, or None. Looks in
    data/<Species>/<Accession>/ (downloads) then data/genomes/ (manual copies).
    """
    folder = download_folder(species_name, accession)
    if folder.is_dir():
        genome = find_genome(folder)
        if genome:
            return genome

    genomes = data_dir() / "genomes"
    if genomes.is_dir():
        for path in sorted(genomes.glob(f"{accession}_*_genomic.fna*")):
            if path.suffix in (".fna", ".gz") and not any(word in path.name.lower() for word in EXCLUDED_WORDS):
                return path
    return None


def ncbi_genome_file(accession):
    """
    {"accession", "assembly_name", "url", "size"} of the NCBI genome FASTA.
    size is the compressed size in bytes (None if the server does not give it).
    """
    report = _request_json(f"{NCBI_API}/genome/accession/{accession}/dataset_report")
    reports = report.get("reports") or []
    if not reports:
        raise ValueError(f"Assemblage {accession} introuvable dans NCBI.")

    assembly_name = (reports[0].get("assembly_info") or {}).get("assembly_name")
    filename = f"{accession}_{assembly_name}_genomic.fna.gz"
    url = f"{NCBI_FTP}{_ncbi_ftp_path(accession, assembly_name)}/{filename}"

    response = requests.head(url, headers=HEADERS, timeout=TIMEOUT, allow_redirects=True)
    response.raise_for_status()
    length = response.headers.get("Content-Length")

    return {"accession": accession, "assembly_name": assembly_name, "url": url,
            "size": int(length) if length and length.isdigit() else None}


def download_ncbi_genome(species_name, genome_file, progress=None):
    """
    Download the genome with tardigene/web (_download_files, with resume and
    gzip check) into data/<Species>/<Accession>/. Returns the local path.
    progress(downloaded, total) is called while the file arrives.
    """
    assembly = _normalize_assembly(
        source="NCBI",
        species=species_name,
        accession=genome_file["accession"],
        assembly_name=genome_file["assembly_name"],
        size=genome_file.get("size"),
        files={"fna": [genome_file["url"]], "gff": [], "faa": []},
    )

    result = _download_files(assembly, ["fna"], base_folder=str(data_dir()), progress=progress)
    paths = result["files"].get("fna", [])
    if not paths:
        errors = "; ".join(f"{key} : {value}" for key, value in result["errors"].items())
        raise RuntimeError(errors or "téléchargement impossible")

    save_metadata(assembly, result)
    return Path(paths[0])


def download_ncbi_annotation(species_name, genome_file):
    """
    Download the NCBI annotation (GFF) and proteins (FASTA) of an assembly, next
    to its genome. Returns (gff_path, proteins_path); (None, None) when NCBI has
    no annotation for this assembly (many tardigrade assemblies are not annotated).
    """
    base_url = genome_file["url"][:-len("_genomic.fna.gz")]
    urls = {"gff": base_url + "_genomic.gff.gz", "faa": base_url + "_protein.faa.gz"}

    available = {}
    for kind, url in urls.items():
        response = requests.head(url, headers=HEADERS, timeout=TIMEOUT, allow_redirects=True)
        if response.status_code == 200:
            available[kind] = [url]
    if "gff" not in available:
        return None, None

    assembly = _normalize_assembly(
        source="NCBI",
        species=species_name,
        accession=genome_file["accession"],
        assembly_name=genome_file["assembly_name"],
        files={"fna": [], "gff": available.get("gff", []), "faa": available.get("faa", [])},
    )
    result = _download_files(assembly, list(available), base_folder=str(data_dir()))
    gff = result["files"].get("gff", [])
    proteins = result["files"].get("faa", [])
    if not gff:
        raise RuntimeError("téléchargement des annotations impossible")
    return Path(gff[0]), Path(proteins[0]) if proteins else None


def download_ncbi_cds(species_name, genome_file):
    """
    Download the coding sequences (DNA) of an NCBI assembly, next to its genome:
    <accession>_<assembly>_cds_from_genomic.fna.gz. Returns the local path, or
    None when NCBI has no such file (assembly not annotated).
    """
    url = genome_file["url"][:-len("_genomic.fna.gz")] + "_cds_from_genomic.fna.gz"
    path = download_folder(species_name, genome_file["accession"]) / url.rsplit("/", 1)[-1]
    if path.is_file() and path.stat().st_size > 0:
        return path

    response = requests.get(url, headers=HEADERS, timeout=TIMEOUT, stream=True)
    if response.status_code == 404:
        return None
    response.raise_for_status()

    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".part")
    with open(partial, "wb") as handle:
        for chunk in response.iter_content(chunk_size=1 << 20):
            handle.write(chunk)
    partial.replace(path)
    return path


def remove_downloaded_genome(species_name, accession):
    """--force: delete the previous download (and its decompressed copy) to fetch it again."""
    folder = download_folder(species_name, accession)
    if not folder.is_dir():
        return
    for path in list(folder.glob("*_genomic.fna.gz")) + list(folder.glob("*_genomic.fna")):
        path.unlink()


def format_size(size):
    if size is None:
        return "taille inconnue"
    return f"{size / 1024 / 1024:.0f} Mo"
