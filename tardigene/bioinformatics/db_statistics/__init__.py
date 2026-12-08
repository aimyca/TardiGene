"""
Statistiques d'assemblage lues directement dans les bases publiques.

    base.py     AssemblyStatistics (le résultat), StatisticsSource (classe mère)
    ncbi.py     NcbiSource
    ngdc.py     NgdcSource
    ensembl.py  EnsemblSource
"""
from .base import AssemblyStatistics, StatisticsSource, compute_n50, to_int, to_number
from .ensembl import EnsemblSource
from .ncbi import NcbiSource
from .ngdc import NgdcSource

SOURCES = {source.name: source for source in (NcbiSource(), NgdcSource(), EnsemblSource())}


def fetch_statistics(source, identifier):
    if source not in SOURCES:
        raise ValueError(f"Source inconnue : {source}")
    return SOURCES[source].fetch(identifier)
