
#Ajout et mise à jour des assemblages comparés (table Assembly).
"""
SpeciesImporter relie trois choses :
    web/web.py       -> chercher une espèce dans les bases
    db_statistics/   -> lire ses statistiques dans la base choisie
    models.py        -> enregistrer la fiche espèce (Record) et l'assemblage (Assembly)
"""
from tardigene.web.ngdc import search_ngdc
from tardigene.web.web import search_external_databases

from ..models import Assembly, Record
from .db_statistics import fetch_statistics

#stats recopiees telles quelles depuis la base
STAT_FIELDS = ("genome_size", "n_sequences", "n50", "gc", "genes", "busco")


class SpeciesImporter:
    #noms des sources dans web.py -> codes utilises par db_statistics
    SOURCE_CODES = {"NCBI": "NCBI", "Ensembl Metazoa": "ENSEMBL", "NGDC-CNCB": "NGDC"}

    def search(self, species, ngdc_accession=None):
        #cherche dans NCBI + Ensembl (et NGDC si une accession est donnée)
        if species:
            return search_external_databases(species, ngdc_accession)
        try:
            return {"assemblies": search_ngdc(ngdc_accession), "errors": {}}
        except Exception as error:
            return {"assemblies": [], "errors": {"NGDC-CNCB": str(error)}}

    def add(self, source, identifier, species_name="", assembly_id=""):
        #lit les stats dans la base puis cree ou met a jour l'assemblage
        stats = fetch_statistics(source, identifier)
        assembly_id = assembly_id or stats.accession or identifier
        existing = Assembly.objects.filter(id=assembly_id).first()

        values = self.merge(stats, existing)
        values["species"] = self.get_record(species_name or stats.species_name or identifier)
        values["source"] = existing.source if existing and existing.source else source
        values["source_identifier"] = (existing.source_identifier
                                       if existing and existing.source_identifier else identifier)

        assembly, _ = Assembly.objects.update_or_create(id=assembly_id, defaults=values)
        return assembly

    def add_from_search(self, assembly_info):
        #ajoute un resultat de search() (Ensembl s'interroge par nom d'espece)
        source = self.SOURCE_CODES.get(assembly_info.get("source"), "NCBI")
        identifier = assembly_info["accession"]
        if source == "ENSEMBL":
            identifier = assembly_info.get("ensembl_species") or identifier
        return self.add(source, identifier, species_name=assembly_info.get("species") or "",
                        assembly_id=assembly_info["accession"])

    def refresh(self, assembly_id):
        #relit les stats d'un assemblage déjà enregistré
        assembly = Assembly.objects.get(id=assembly_id)
        return self.add(assembly.source, assembly.source_identifier or assembly.id,
                        species_name=assembly.species.scientific_name, assembly_id=assembly.id)

    @classmethod
    def merge(cls, stats, existing):
        #un meme assemblage peut etre dans deux bases : valeur deja connue non remplacee par case vide
        values = {}
        for field in STAT_FIELDS:
            new_value = getattr(stats, field)
            values[field] = getattr(existing, field) if new_value is None and existing else new_value
        values["assembly_level"] = stats.assembly_level or (existing.assembly_level if existing else "")
        values["gene_density"] = cls.gene_density(values["genes"], values["genome_size"])
        return values

    @staticmethod
    def gene_density(genes, genome_size):
        #genes codants par Mb
        return round(genes / (genome_size / 1_000_000), 1) if genes and genome_size else None

    @staticmethod
    def get_record(species_name):
        #fiche espece (Record) existante, sinon creee
        species_name = species_name.strip().replace("_", " ")
        record = Record.objects.filter(scientific_name__iexact=species_name).first()
        if record is not None:
            return record
        return Record.objects.create(scientific_name=species_name, taxonomy="", references="")


importer = SpeciesImporter()

add_species = importer.add
get_record = SpeciesImporter.get_record
