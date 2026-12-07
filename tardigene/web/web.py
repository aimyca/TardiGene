"""
TardiGene - Recherche et récupération de données biologiques
Recherche multi-bases
"""

import os
import json
import requests

from .ensembl import search_ensembl
from .ncbi import _inspect_ncbi, search_ncbi
from .ngdc import search_ngdc
from .config import *



def search_external_databases(species, ngdc_accession=None):
    """
    Recherche une espèce dans NCBI et Ensembl.
    NGDC est également interrogé si une accession GWH est fournie.
    Une erreur sur une source n'empêche pas les autres recherches.
    """

    assemblies = []
    errors = {}

    sources = [
        ("NCBI", search_ncbi, species),
        ("Ensembl Metazoa", search_ensembl, species)
    ]

    if ngdc_accession:
        sources.append(
            ("NGDC-CNCB", search_ngdc, ngdc_accession)
        )

    for source_name, function, argument in sources:
        try:
            assemblies.extend(function(argument))

        except requests.RequestException as error:
            errors[source_name] = (
                "Erreur de communication : " + str(error)
            )

        except (ValueError, KeyError, TypeError) as error:
            errors[source_name] = (
                "Erreur lors de la récupération des données : "
                + str(error)
            )

        except Exception as error:
            errors[source_name] = str(error)

    return {
        "assemblies": assemblies,
        "errors": errors
    }


# Inspection des fichiers

def inspect_assembly_files(assembly):
    """Récupère les fichiers disponibles pour un assemblage.
    
    THIS FUNCTION IS INCOMPLETE
    """

    if assembly.get("source") == "NCBI":
        result = _inspect_ncbi(assembly)

        assembly["files"] = {
            kind: result.get(kind, [])
            for kind in FILE_TYPES
        }

        assembly.setdefault("extra", {})

        assembly["extra"]["feature_count"] = (
            result.get("feature_count_data")
        )

        assembly["extra"]["other_files"] = {
            "gbff": result.get("gbff", []),
            "feature_count": result.get("feature_count", [])
        }

    return assembly


#Sauvegarde des métadonnées

def save_metadata(assembly, download_result):
    """Enregistre les métadonnées et les résultats du téléchargement."""

    if not download_result.get("directory"):
        return None

    metadata = {
        "assembly": assembly,
        "available_files": assembly.get("files", {}),
        "downloaded_files": download_result["files"],
        "download_errors": download_result["errors"]
    }

    path = os.path.join(download_result["directory"], "metadata.json")

    with open(path, "w", encoding="utf-8") as output:
        json.dump(metadata, output, indent=4, ensure_ascii=False)

    return path
