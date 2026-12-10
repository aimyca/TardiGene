"""
Commons for web utilities 
"""

import os
import re
import tempfile
import time
from urllib.parse import urlparse

import requests

from tardigene.utils import is_allowed_url, is_valid_gzip
from .config import *

def _request_json(url, params=None):
    """Effectue une requête API et retourne les données JSON."""

    response = requests.get(
        url,
        params=params,
        headers=HEADERS,
        timeout=TIMEOUT
    )
    response.raise_for_status()

    return response.json()


def _normalize_assembly(
    source,
    species,
    accession,
    assembly_name=None,
    assembly_level=None,
    size=None,
    release_date=None,
    bioproject=None,
    files=None,
    extra=None
):
    """Uniformise les métadonnées des différentes bases."""

    return {
        "source": source,
        "species": species,
        "accession": accession,
        "assembly_name": assembly_name,
        "assembly_level": assembly_level,
        "size": size,
        "release_date": release_date,
        "bioproject": bioproject,
        "files": files or {kind: [] for kind in FILE_TYPES},
        "extra": extra or {}
    }

# Téléchargement avec reprise

def _download_file(url, local_path, progress=None):
    """
    Télécharge un fichier avec reprise en cas d'interruption.
    Le fichier temporaire est conservé entre les tentatives.
    progress(downloaded, total) est appelé après chaque bloc reçu
    (total vaut None si le serveur ne donne pas la taille).

    EXCLUSIVELY USED DURING DATABASE FILLING & MANAGEMENT

    Notes : 
        Temporary files are better handled by the `tempfile` module
        Functions should perform only one type of action, use private functions if needed
    """

    if not is_allowed_url(url):
        raise ValueError("URL de téléchargement non autorisée.")

    temporary = tempfile.NamedTemporaryFile()
    failures_without_progress = 0
    last_error = None

    while failures_without_progress < MAX_FAILURES_WITHOUT_PROGRESS:
        size_before = (
            os.path.getsize(temporary.name)
            if os.path.exists(temporary.name)
            else 0
        )

        headers = (
            {"Range": f"bytes={size_before}-"}
            if size_before else {}
        )

        print(
            f"Téléchargement {os.path.basename(local_path)}"
            + (
                f" (reprise à {size_before/2**20} Moctets)"
                if size_before else ""
            )
        )

        try:
            with requests.get(
                url,
                stream=True,
                timeout=TIMEOUT,
                headers=headers
            ) as response:

                if response.status_code == 416:
                    if os.path.exists(temporary.name):
                        os.unlink(temporary.name)

                    raise IOError(
                        "Reprise refusée (416), nouveau téléchargement."
                    )

                response.raise_for_status()
                length = response.headers.get("Content-Length")

                if size_before and response.status_code == 206:
                    print("Serveur : reprise acceptée (206).")
                    mode = "ab"
                    expected_total = (
                        size_before + int(length)
                        if length is not None else None
                    )

                elif size_before and response.status_code == 200:
                    print(
                        "Serveur : reprise non acceptée (200), "
                        "le fichier repart de zéro."
                    )
                    mode = "wb"
                    size_before = 0
                    expected_total = (
                        int(length) if length is not None else None
                    )

                else:
                    mode = "wb" if not size_before else "ab"
                    expected_total = (
                        size_before + int(length)
                        if length is not None else None
                    )

                with open(temporary.name, mode) as output:
                    downloaded = size_before
                    for block in response.iter_content(
                        chunk_size=1024 * 1024
                    ):
                        if block:
                            output.write(block)
                            downloaded += len(block)
                            if progress:
                                progress(downloaded, expected_total)

            size_now = os.path.getsize(temporary.name)

            if size_now > size_before:
                failures_without_progress = 0
            else:
                failures_without_progress += 1

            if (
                expected_total is not None
                and size_now != expected_total
            ):
                raise IOError(
                    f"Taille incomplète ({size_now/2**20}/{expected_total/2**20})"
                )

            if not is_valid_gzip(temporary.name):
                os.unlink(temporary.name)
                raise IOError(
                    "Le fichier téléchargé n'est pas un gzip valide."
                )

            mode = "wb"
            with open(local_path, mode) as handle:
                temporary.seek(0)
                content = temporary.read()
                handle.write(content)

            print("Téléchargement terminé et vérifié.")

            return True, None

        except Exception as error:
            last_error = str(error)
            print("Interruption :", error)

            size_after = (
                os.path.getsize(temporary.name)
                if os.path.exists(temporary.name)
                else 0
            )

            if size_after <= size_before:
                failures_without_progress += 1

            if failures_without_progress < MAX_FAILURES_WITHOUT_PROGRESS:
                print(
                    f"Nouvel essai dans {PAUSE_BETWEEN_ATTEMPTS} s..."
                )
                time.sleep(PAUSE_BETWEEN_ATTEMPTS)

    return False, (
        f"Abandon après {MAX_FAILURES_WITHOUT_PROGRESS} essais "
        f"consécutifs sans progression. Dernière erreur : {last_error}"
    )


def _download_files(assembly, types_to_download, base_folder="data", progress=None):
    """Télécharge les fichiers sélectionnés pour un assemblage.

    EXCLUSIVELY USED DURING DATABASE FILLING & MANAGEMENT
    """

    for kind in types_to_download:
        if kind not in FILE_TYPES:
            raise ValueError(f"Type de fichier invalide : {kind}") # InvalidFormatError

    species_name = assembly.get("species", "unknown_species") 
    accession = assembly.get("accession", "unknown_assembly")

    species_folder = re.sub(
        r"[^A-Za-z0-9_.-]",
        "_",
        species_name.replace(" ", "_")
    )

    assembly_folder = re.sub(
        r"[^A-Za-z0-9_.-]",
        "_",
        str(accession)
    )

    destination = os.path.join(
        base_folder,
        species_folder,
        assembly_folder
    )

    directory_created = False

    downloaded = {}
    errors = {}

    for kind in types_to_download:
        urls = assembly.get("files", {}).get(kind, [])

        if not urls:
            errors[f"{kind}_indisponible"] = "Fichier indisponible."
            print(f"{kind.upper()} indisponible pour cette source.")
            continue

        downloaded[kind] = []

        for url in urls:
            filename = os.path.basename(urlparse(url).path)

            if not filename:
                errors[f"{kind}_sans_nom"] = "Nom de fichier invalide."
                continue

            if not is_allowed_url(url):
                errors[filename] = (
                    "Domaine non autorisé, téléchargement refusé."
                )
                print("Refusé (domaine non autorisé) :", url)
                continue

            # Création du dossier seulement avant le premier téléchargement réel
            if not directory_created:
                os.makedirs(destination, exist_ok=True)
                directory_created = True

            local_path = os.path.join(destination, filename)

            if (
                os.path.exists(local_path)
                and is_valid_gzip(local_path)
            ):
                print("Déjà présent et valide :", filename)
                downloaded[kind].append(local_path)
                continue

            if os.path.exists(local_path):
                os.remove(local_path)

            success, message = _download_file(url, local_path, progress)

            if success:
                downloaded[kind].append(local_path)
            else:
                errors[filename] = message or "Échec du téléchargement."

        if not downloaded[kind]:
            downloaded.pop(kind)

    return {
        "files": downloaded,
        "errors": errors,
        "directory": destination if directory_created else None
    }

