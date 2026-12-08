#NCBI Datasets : toutes les stats sont donnees directement
from .base import AssemblyStatistics, StatisticsSource, pick, to_int, to_number


class NcbiSource(StatisticsSource):
    name = "NCBI"
    API = "https://api.ncbi.nlm.nih.gov/datasets/v2"

    def url(self, accession):
        return f"{self.API}/genome/accession/{accession}/dataset_report"

    def parse(self, data):
        reports = data.get("reports") or []
        if not reports:
            raise ValueError("Accession introuvable dans NCBI.")
        report = reports[0]
        stats = pick(report, "assembly_stats", "assemblyStats") or {}
        annotation = pick(report, "annotation_info", "annotationInfo") or {}
        gene_counts = pick(pick(annotation, "stats") or {}, "gene_counts", "geneCounts") or {}

        return AssemblyStatistics(
            species_name=pick(pick(report, "organism") or {}, "organism_name", "organismName"),
            accession=pick(report, "accession"),
            assembly_level=pick(pick(report, "assembly_info", "assemblyInfo") or {},
                                "assembly_level", "assemblyLevel"),
            genome_size=to_int(pick(stats, "total_sequence_length", "totalSequenceLength")),
            n_sequences=to_int(pick(stats, "number_of_scaffolds", "numberOfScaffolds",
                                    "number_of_contigs", "numberOfContigs")),
            n50=to_int(pick(stats, "scaffold_n50", "scaffoldN50", "contig_n50", "contigN50")),
            gc=to_number(pick(stats, "gc_percent", "gcPercent")),
            # Seulement si l'assemblage est annoté par NCBI
            genes=to_int(pick(gene_counts, "protein_coding", "proteinCoding")),
            busco=self.busco_percent(pick(annotation, "busco") or {}),
        )

    @staticmethod
    def busco_percent(busco):
        #NCBI donne une fraction (0.952) -> pourcentage (95.2)
        complete = to_number(pick(busco, "complete"))
        if complete is not None and complete <= 1:
            return round(complete * 100, 1)
        return complete
