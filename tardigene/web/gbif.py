"""
Taxonomy of a species from the GBIF Backbone Taxonomy
"""

from .common import _request_json
from .config import *

RANKS = ("phylum", "class", "order", "family", "genus")


def gbif_taxonomy(name):
    """Taxonomie (embranchement → genre) d'un nom d'espèce, ou None si GBIF ne le connaît pas."""

    name = " ".join(name.split())
    if not name:
        return None

    data = _request_json(f"{GBIF_API}/species/match", params={"name": name, "verbose": "false"})

    match_type = data.get("matchType", "NONE")
    if match_type == "NONE" or data.get("kingdom") != "Animalia":
        return None

    ranks = {rank: data.get(rank) or "" for rank in RANKS}
    if not any(ranks.values()):
        return None

    return {
        "ranks": ranks,
        "matched_name": data.get("canonicalName") or "",
        # EXACT, FUZZY (close spelling) or HIGHERRANK (only the genus is known)
        "match_type": match_type,
        "is_tardigrade": ranks["phylum"] == "Tardigrada",
    }
