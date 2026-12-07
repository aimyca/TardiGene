"""
Read the detection results (JSON written by `detect_genes_of_interest`)
and prepare them for the templates.

The JSON file is regenerated locally and not tracked by git: when it does not
exist (detection never run), load_detection_results() returns None and the
pages show a message instead of an error.
"""

import json
from pathlib import Path

from django.conf import settings

from .catalog import GENES_OF_INTEREST, REFERENCE_FUNCTIONS, uniprot_entry_url


def results_path():
    default = Path(settings.BASE_DIR) / "data" / "genes_of_interest_detection.json"
    return Path(getattr(settings, "GENES_OF_INTEREST_RESULTS", default))


def load_detection_results():
    """Return the detection results, or None if detection was never run (or the file is unreadable)."""
    try:
        with open(results_path(), encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return None

    if not isinstance(data, dict) or not isinstance(data.get("species"), dict):
        return None
    return data


def load_reference_functions():
    """{gene slug: {"accession", "function"}} from the UniProt functions file ({} if absent)."""
    try:
        with open(REFERENCE_FUNCTIONS, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {}

    genes = data.get("genes") if isinstance(data, dict) else None
    return genes if isinstance(genes, dict) else {}


def split_first_sentence(text):
    """
    Split a UniProt text into (first sentence, rest).
    A sentence ends with '.', '!' or '?' followed by a space and a capital
    letter, outside parentheses (so "(PubMed:1, e.g. X)" is never cut).
    """
    depth = 0
    for index, char in enumerate(text):
        if char == "(":
            depth += 1
        elif char == ")":
            depth = max(depth - 1, 0)
        elif char in ".!?" and depth == 0:
            rest = text[index + 1:]
            stripped = rest.lstrip()
            if stripped and stripped[0].isupper() and len(stripped) < len(rest):
                return text[:index + 1], stripped
    return text, ""


def gene_function(gene, functions):
    """Role of a gene from UniProt, ready for the template, or None."""
    entry = functions.get(gene.slug)
    if not entry or not entry.get("function"):
        return None

    first, rest = split_first_sentence(entry["function"])
    return {
        "accession": entry.get("accession", ""),
        "url": uniprot_entry_url(entry.get("accession", "")),
        "first_sentence": first,
        "rest": rest,
    }


def catalogue_with_detection(results, functions=None, genes=GENES_OF_INTEREST):
    """
    One row per gene of interest (all of them, or the given genes) for the gene list page:
    {"gene": GeneOfInterest, "detected_in": [species names] or None,
     "function": UniProt role (see gene_function) or None}.
    detected_in is None when detection was never run.
    """
    if functions is None:
        functions = load_reference_functions()

    rows = []
    for gene in genes:
        detected_in = None
        if results is not None:
            detected_in = sorted(
                species for species, genes in results["species"].items()
                if genes.get(gene.slug, {}).get("status") == "found"
            )
        rows.append({"gene": gene, "detected_in": detected_in,
                     "function": gene_function(gene, functions)})
    return rows


def species_report(results, species_name):
    """
    One row per gene of interest for a species page:
    {"gene": GeneOfInterest, "status": ..., "hit": best hit or None, "loci": int}.
    status: found, not_found, no_reference, or no_database (the species has
    no BLAST database, so it was not searched).
    Returns None when detection was never run.
    """
    if results is None:
        return None

    species_results = results["species"].get(species_name)
    rows = []
    for gene in GENES_OF_INTEREST:
        if not gene.has_reference:
            rows.append({"gene": gene, "status": "no_reference", "hit": None, "loci": 0})
            continue
        if species_results is None:
            rows.append({"gene": gene, "status": "no_database", "hit": None, "loci": 0})
            continue

        result = species_results.get(gene.slug, {})
        status = result.get("status", "not_found")
        rows.append({
            "gene": gene,
            "status": status,
            "hit": result.get("best_hit") if status == "found" else None,
            "loci": result.get("loci", 0),
        })
    return rows
