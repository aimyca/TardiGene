from dataclasses import dataclass
from typing import Optional

import requests


def to_number(value):
    #45,5 %', '104,154,999' ou 'NA' -> nombre (float) ou None
    if value in (None, "", "NA"):
        return None
    try:
        return float(str(value).replace(",", "").replace("%", ""))
    except ValueError:
        return None


def to_int(value):
    number = to_number(value)
    return int(number) if number is not None else None


def pick(data, *keys):
    #1ere clef (NCBI écrit parfois contig_n50, parfois contigN50)
    if not isinstance(data, dict):
        return None
    for key in keys:
        if data.get(key) not in (None, ""):
            return data[key]
    return None


def compute_n50(lengths):
    #longueur de seq qui fait depasser le demi genome
    lengths = sorted(lengths, reverse=True)
    half_total = sum(lengths) / 2
    cumulative = 0
    for length in lengths:
        cumulative += length
        if cumulative >= half_total:
            return length
    return None


@dataclass
class AssemblyStatistics:
    #stats d'un assemblage, au même format peu importe la base
    species_name: Optional[str] = None
    accession: Optional[str] = None
    assembly_level: Optional[str] = None
    genome_size: Optional[int] = None   # pb
    n_sequences: Optional[int] = None
    n50: Optional[int] = None           # pb
    gc: Optional[float] = None          # %
    genes: Optional[int] = None         # gènes codant des protéines
    busco: Optional[float] = None       # % complet


class StatisticsSource:
    """
    Classe mère d'une base publique. Chaque base fille définit :
      - url(identifier) : l'adresse à interroger ;
      - parse(data)     : la lecture de la réponse -> AssemblyStatistics.
    fetch() est commun : télécharger puis lire.
    """
    name = ""
    HEADERS = {"Accept": "application/json", "User-Agent": "TardiGene/1.0"}
    TIMEOUT = (30, 120)

    def fetch(self, identifier):
        return self.parse(self.download(self.url(identifier)))

    def download(self, url, as_json=True):
        response = requests.get(url, headers=self.HEADERS, timeout=self.TIMEOUT)
        response.raise_for_status()
        return response.json() if as_json else response.text

    def url(self, identifier):
        raise NotImplementedError

    def parse(self, data):
        raise NotImplementedError
