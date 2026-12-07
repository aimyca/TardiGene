from django import forms
from django.contrib import admin

from .models import Assembly, Gene, Record


class RecordAdminForm(forms.ModelForm):
    """
    add_species creates species with an empty taxonomy and no references,
    but both fields are required in the model: without this form such a
    species could not be saved from /admin/ (models.py is left unchanged).
    """

    class Meta:
        model = Record
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ("taxonomy", "references"):
            self.fields[name].required = False


# Species: superusers can fix a name, a taxonomy or a description from /admin/
@admin.register(Record)
class RecordAdmin(admin.ModelAdmin):
    form = RecordAdminForm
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