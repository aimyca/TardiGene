from django.contrib import admin

from .models import Assembly, Gene, Record


# Species: superusers can fix a name, a taxonomy or a description from /admin/
@admin.register(Record)
class RecordAdmin(admin.ModelAdmin):
    list_display = ("scientific_name", "name", "taxonomy")
    search_fields = ("scientific_name", "name", "taxonomy")


@admin.register(Assembly)
class AssemblyAdmin(admin.ModelAdmin):
    list_display = ("id", "species", "source", "assembly_level")
    search_fields = ("id", "species__scientific_name")
    list_filter = ("source",)


@admin.register(Gene)
class GeneAdmin(admin.ModelAdmin):
    list_display = ("gene_id", "gene_name", "protein_accession")
    search_fields = ("gene_id", "gene_name", "protein_accession")