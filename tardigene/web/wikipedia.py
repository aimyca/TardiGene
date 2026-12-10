"""
Short description of a species from Wikipedia (French page first, then English)
"""

import re

import requests

from .config import *

# Link kept at the end of the description to cite its source (Wikipedia or GBIF)
SOURCE_LINE = "Source : {label} ({url})"
SOURCE_PATTERN = re.compile(
    r"\n*Source : (?:Wikipédia|GBIF) \((https://(?:(?:fr|en)\.wikipedia\.org|www\.gbif\.org)/\S+)\)\s*$")
WIKIPEDIA_URL = re.compile(r"^https://(fr|en)\.wikipedia\.org/wiki/\S+$")
GBIF_URL = re.compile(r"^https://www\.gbif\.org/species/\d+$")
GBIF_MATCH = "https://api.gbif.org/v1/species/match"


def wikipedia_summary(name, languages=("fr", "en")):
    """Résumé Wikipédia d'une espèce, ou None si aucune page ne correspond."""

    name = " ".join(name.split())
    if not name or name.endswith(" sp."):
        return None

    for language in languages:
        response = requests.get(
            f"https://{language}.wikipedia.org/api/rest_v1/page/summary/{name.replace(' ', '_')}",
            headers=HEADERS,
            timeout=TIMEOUT,
        )
        if response.status_code == 404:
            continue
        response.raise_for_status()

        data = response.json()
        extract = (data.get("extract") or "").strip()
        url = data.get("content_urls", {}).get("desktop", {}).get("page", "")
        if data.get("type") != "standard" or not extract or not WIKIPEDIA_URL.match(url):
            continue

        return {"language": language, "title": data.get("title", name), "extract": extract, "url": url,
                "source": "Wikipédia"}

    return None


def gbif_summary(name):
    """
    Factual sentence built from the GBIF backbone (author, family, order, class),
    for tardigrade species without a Wikipedia page; None if GBIF has no exact match.
    """
    name = " ".join(name.split())
    if not name or name.endswith(" sp."):
        return None

    response = requests.get(GBIF_MATCH, params={"name": name, "strict": "true"},
                            headers=HEADERS, timeout=TIMEOUT)
    response.raise_for_status()
    data = response.json()
    if (data.get("matchType") != "EXACT" or data.get("rank") != "SPECIES"
            or data.get("phylum") != "Tardigrada" or not data.get("usageKey")):
        return None

    canonical = data.get("canonicalName") or name
    scientific = data.get("scientificName") or canonical
    authorship = scientific[len(canonical):].strip() if scientific.startswith(canonical) else ""

    sentence = canonical + (f" {authorship}" if authorship else "") + " est une espèce de tardigrades"
    if data.get("family"):
        sentence += f" de la famille des {data['family']}"
    ranks = [f"{label} {data[key]}" for key, label in (("order", "ordre"), ("class", "classe")) if data.get(key)]
    if ranks:
        sentence += f" ({', '.join(ranks)})"
    sentence += "."

    return {"language": "fr", "title": canonical, "extract": sentence,
            "url": f"https://www.gbif.org/species/{data['usageKey']}", "source": "GBIF"}


def species_summary(name):
    """Wikipedia summary, or else the GBIF sentence; None if neither is found."""
    try:
        summary = wikipedia_summary(name)
    except requests.RequestException:
        summary = None
    return summary or gbif_summary(name)


def source_label(url):
    """'GBIF' or 'Wikipédia', from the source link."""
    return "GBIF" if GBIF_URL.match(url or "") else "Wikipédia"


def add_source(description, url):
    """Ajoute le lien source (Wikipédia ou GBIF) à la fin de la description."""
    description = description.strip()
    if not description or not (WIKIPEDIA_URL.match(url or "") or GBIF_URL.match(url or "")):
        return description
    description = SOURCE_PATTERN.sub("", description).rstrip()
    return description + "\n\n" + SOURCE_LINE.format(label=source_label(url), url=url)


def split_source(description):
    """Sépare la description et son lien Wikipédia : (texte, url ou "")."""
    match = SOURCE_PATTERN.search(description or "")
    if not match:
        return description or "", ""
    return description[:match.start()].rstrip(), match.group(1)
