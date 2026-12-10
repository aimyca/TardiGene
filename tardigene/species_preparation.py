"""
Prepare the genome of a species for BLAST, in the background.

After an import is validated, the genome (uploaded by the contributor, or
downloaded from NCBI) is turned into a BLAST database and the genes of interest
are searched in it. This takes minutes, so the page does not wait: the
"prepare_species" command runs in a separate process and writes its progress in
data/imports/preparation/<Species>.json, read by the species page.
"""

import json
import subprocess
import sys
from datetime import datetime, timedelta

from django.conf import settings

from .genes_of_interest import genomes

STATUS_DIR = settings.BASE_DIR / "data" / "imports" / "preparation"

# A preparation still "running" after this delay is considered lost
MAX_DURATION = timedelta(hours=3)

# step -> (number, label) shown on the species page
STEPS = {
    "waiting": (0, "Démarrage"),
    "download": (1, "Téléchargement du génome"),
    "blast": (2, "Création de la base BLAST"),
    "detection": (3, "Recherche des gènes d'intérêt"),
    "genes": (4, "Annotation et protéines (NCBI)"),
}


def status_path(species_name):
    return STATUS_DIR / f"{genomes.safe_folder(species_name)}.json"


def log_path(species_name):
    return STATUS_DIR / f"{genomes.safe_folder(species_name)}.log"


def write_status(species_name, **fields):
    """Update the status file of a species (keeps the fields that are not given)."""
    STATUS_DIR.mkdir(parents=True, exist_ok=True)
    status = read_raw_status(species_name) or {"species": species_name}
    status.update(fields, updated_at=datetime.now().isoformat(timespec="seconds"))
    path = status_path(species_name)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)
    return status


def read_raw_status(species_name):
    try:
        return json.loads(status_path(species_name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def process_is_alive(pid):
    """True if the process exists and is not a zombie (Linux / WSL)."""
    try:
        with open(f"/proc/{pid}/stat", encoding="utf-8") as stat:
            return stat.read().split(") ")[-1][:1] != "Z"
    except OSError:
        return False


def read_status(species_name):
    """
    Status of the preparation, or None if it was never started.

    status: "running", "done", "failed" or "unavailable" (no genome to prepare).
    A "running" preparation whose process has stopped is reported as failed.
    """
    status = read_raw_status(species_name)
    if not status or status.get("status") != "running":
        return status

    started = datetime.fromisoformat(status.get("started_at", status["updated_at"]))
    pid = status.get("pid")
    if (pid and not process_is_alive(pid)) or datetime.now() - started > MAX_DURATION:
        status = write_status(species_name, status="failed",
                              message="La préparation a été interrompue (serveur arrêté ?).")
    return status


def is_running(species_name):
    status = read_status(species_name)
    return bool(status) and status.get("status") == "running"


def genome_source(species_name, accession=None, genome_file=None):
    """
    What can be prepared: an uploaded genome and/or an NCBI accession, or None.
    The uploaded genome is used for BLAST; the accession for the NCBI annotation.
    """
    source = {}
    if genome_file:
        source["genome"] = str(genome_file)
    if accession and genomes.is_ncbi_accession(accession):
        source["accession"] = accession
    return source or None


def start_preparation(species_name, accession=None, genome_file=None, genes_only=False):
    """
    Launch "prepare_species" in the background and return its status.

    Nothing is launched if a preparation is already running for this species.
    Without an uploaded genome or an NCBI accession (Ensembl-only or NGDC
    assemblies), the status says that no genome can be prepared.
    """
    if is_running(species_name):
        return read_status(species_name)

    source = genome_source(species_name, accession, None if genes_only else genome_file)
    if source is None:
        if genomes.has_blast_db(species_name):
            return read_status(species_name)
        return write_status(
            species_name, status="unavailable", step=None, pid=None,
            message="Aucun génome téléchargeable automatiquement (seuls les assemblages "
                    "NCBI GCA_/GCF_ le sont) : seules les statistiques sont disponibles.")

    command = [sys.executable, str(settings.BASE_DIR / "manage.py"), "prepare_species",
               "--species", species_name]
    if "genome" in source:
        command += ["--genome", source["genome"]]
    if "accession" in source:
        command += ["--accession", source["accession"]]
    if genes_only:
        command.append("--genes-only")

    write_status(species_name, status="running", step="genes" if genes_only else "waiting",
                 message="", pid=None, percent=None,
                 started_at=datetime.now().isoformat(timespec="seconds"), **source)

    STATUS_DIR.mkdir(parents=True, exist_ok=True)
    with open(log_path(species_name), "ab") as log:
        process = subprocess.Popen(
            command, cwd=settings.BASE_DIR, stdin=subprocess.DEVNULL,
            stdout=log, stderr=subprocess.STDOUT,
            start_new_session=True,  # keeps running if the web server restarts
        )
    return write_status(species_name, pid=process.pid)


def megabytes(size):
    return f"{(size or 0) / 1024 / 1024:.0f} Mo"


def describe(species_name):
    """Text and state shown on the species page."""
    status = read_status(species_name)
    blast_ready = genomes.has_blast_db(species_name)

    if status and status.get("status") == "running":
        number, label = STEPS.get(status.get("step"), STEPS["waiting"])
        percent = status.get("percent") if status.get("step") == "download" else None
        detail = ""
        if percent is not None and status.get("total"):
            detail = f"{percent} % ({megabytes(status.get('downloaded'))} sur {megabytes(status['total'])})"
        return {"state": "running", "step": number, "step_label": label,
                "percent": percent, "detail": detail,
                "text": f"Préparation du génome en cours, étape {number}/{len(STEPS) - 1} : {label}…"}
    # A BLAST database already built stays usable even if a later attempt failed
    if blast_ready:
        return {"state": "ready", "text": "Génome disponible pour le BLAST.",
                "detail": status.get("message", "") if status and status.get("status") == "done" else ""}
    if status and status.get("status") == "failed":
        return {"state": "failed", "text": "La préparation du génome a échoué : "
                                           + status.get("message", "erreur inconnue.")}
    if status and status.get("status") == "unavailable":
        return {"state": "unavailable", "text": status.get("message", "")}
    return {"state": "missing", "text": "Le génome de cette espèce n'est pas encore préparé pour le BLAST."}
