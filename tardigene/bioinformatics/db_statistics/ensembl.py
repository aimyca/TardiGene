
#Ensembl Metazoa : donne la longueur de chaque seq mais pas le N50, seule stat qu'on calcule (avec compute_n50)

from .base import AssemblyStatistics, StatisticsSource, compute_n50, to_int


class EnsemblSource(StatisticsSource):
    name = "ENSEMBL"
    API = "https://rest.ensembl.org"

    def url(self, ensembl_species):
        return f"{self.API}/info/assembly/{ensembl_species}"

    def parse(self, data):
        lengths = [region["length"] for region in data.get("top_level_region", [])
                   if isinstance(region, dict) and region.get("length")]
        return AssemblyStatistics(
            accession=data.get("assembly_accession"),
            assembly_level=data.get("assembly_level"),
            genome_size=to_int(data.get("golden_path")) or (sum(lengths) or None),
            n_sequences=len(lengths) or None,
            n50=compute_n50(lengths),
        )
