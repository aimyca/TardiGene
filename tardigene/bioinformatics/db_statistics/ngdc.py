
#NGDC-CNCB : l'API ne donne pas les stats, on les lit sur la page web de l'assemblage. fetch() est donc redefini

import re

from .base import AssemblyStatistics, StatisticsSource, to_int, to_number


class NgdcSource(StatisticsSource):
    name = "NGDC"
    API = "https://ngdc.cncb.ac.cn/gwh/api/public"
    PAGE = "https://ngdc.cncb.ac.cn/gwh/Assembly/{id}/show"

    def url(self, accession):
        return f"{self.API}/assembly/{accession}"

    def fetch(self, accession):
        metadata = self.download(self.url(accession))
        html = self.download(self.PAGE.format(id=metadata["id"]), as_json=False)
        stats = self.parse(html)
        stats.species_name = metadata.get("organism")
        stats.accession = metadata.get("assemblyAccession") or accession
        stats.assembly_level = metadata.get("assemblyLevel")
        return stats

    def parse(self, html):
        text = re.sub(r"<[^>]+>", " ", html)   #retire les balises HTML
        text = re.sub(r"\s+", " ", text)        #espaces multiples -> un seul

        def find(pattern):
            match = re.search(pattern, text, flags=re.IGNORECASE)
            return match.group(1) if match else None

        return AssemblyStatistics(
            genome_size=to_int(find(r"Genome size \(bp\)\s*([\d,]+)")),
            gc=to_number(find(r"GC content\s*([\d.]+)\s*%")),
            n_sequences=to_int(find(r"Genome sequence No\.\s*([\d,]+)")),
            n50=to_int(find(r"Genome sequence N50 \(bp\)\s*([\d,]+)")),
            genes=to_int(find(r"(?:Number of genes|Gene number|Gene No\.)\s*(?:\(\w+\))?\s*([\d,]+)")),
        )
