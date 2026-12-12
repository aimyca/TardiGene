"""Server-side checks of the import form (the same rules as import_data.js)."""

import re
from pathlib import Path

from django import forms

from .models import Record
from .web.wikipedia import add_source

SPECIES_NAME = re.compile(r"[A-Za-z][A-Za-z0-9 .\-]{2,254}")

ALLOWED_EXTENSIONS = {
    "protein": (".faa", ".fa", ".fasta"),
    "genome": (".fna", ".fa", ".fasta"),
    "annotation": (".gff3", ".gff", ".gtf"),
    "csv": (".csv",),
}

PUBLIC_SOURCES = ("NCBI", "ENSEMBL", "NGDC")

# Largest file accepted at import (the same limit is checked in import_data.js)
MAX_UPLOAD_SIZE = 500 * 1024 * 1024

NCBI_ACCESSION = re.compile(r"^GC[AF]_\d{9}\.\d+$")
NGDC_ACCESSION = re.compile(r"^GWH[A-Z]{4}\d{8}(\.\d+)?$")
DOI_OR_PMID = re.compile(
    r"^((https?://(dx\.)?doi\.org/|doi:\s*)?10\.\d{4,9}/\S+|(PMID:?\s*)?\d{1,9})$",
    re.IGNORECASE,
)


def source_of_accession(accession):
    """Public database of an accession typed by hand, or None."""
    if NCBI_ACCESSION.match(accession):
        return "NCBI"
    if NGDC_ACCESSION.match(accession):
        return "NGDC"
    return None


class ImportForm(forms.Form):
    data_type = forms.ChoiceField(choices=[(key, key) for key in ALLOWED_EXTENSIONS])
    species_mode = forms.ChoiceField(choices=[("existing", "existing"), ("new", "new")])
    species = forms.CharField(required=False)

    new_species_name = forms.CharField(required=False, max_length=255)
    new_species_taxonomy = forms.CharField(required=False, max_length=2048)
    new_species_description = forms.CharField(required=False)
    new_species_description_source = forms.CharField(required=False, max_length=500)

    # Public assembly: typed by hand, or chosen in the search results
    assembly_accession = forms.CharField(required=False, max_length=255)
    assembly_source = forms.CharField(required=False)
    assembly_identifier = forms.CharField(required=False, max_length=255)

    biological_file = forms.FileField(required=False)

    origin = forms.CharField(max_length=255)
    doi = forms.CharField(required=False, max_length=255)
    contributor_name = forms.CharField(max_length=255)
    contributor_email = forms.EmailField()
    institution = forms.CharField(required=False, max_length=255)
    sharing_rights = forms.BooleanField()

    REQUIRED_LABELS = {
        "data_type": "le type de fichier",
        "species_mode": "l'espèce concernée",
        "origin": "la source des données",
        "contributor_name": "le nom du contributeur",
        "contributor_email": "l'adresse e-mail",
        "sharing_rights": "la déclaration des droits de partage",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, label in self.REQUIRED_LABELS.items():
            self.fields[name].error_messages["required"] = f"Veuillez renseigner {label}."
        self.fields["contributor_email"].error_messages["invalid"] = "Adresse e-mail invalide."
        self.fields["data_type"].error_messages["invalid_choice"] = "Type de fichier inconnu."

    def clean_doi(self):
        doi = self.cleaned_data["doi"].strip()
        if doi and not DOI_OR_PMID.match(doi):
            raise forms.ValidationError("La publication doit être un DOI ou un PMID.")
        return doi

    def clean(self):
        data = super().clean()
        if self.errors:
            return data

        data["species_name"] = self.chosen_species(data)
        data["public_assembly"] = self.chosen_public_assembly(data)
        data["studied_genes"] = self.studied_genes()
        data["new_species_description"] = add_source(
            data.get("new_species_description", ""), data.get("new_species_description_source", ""))

        upload = data.get("biological_file")
        if upload:
            extensions = ALLOWED_EXTENSIONS[data["data_type"]]
            if Path(upload.name).suffix.lower() not in extensions:
                raise forms.ValidationError(
                    "Format de fichier non accepté. Formats autorisés : " + ", ".join(extensions))
            if upload.size > MAX_UPLOAD_SIZE:
                raise forms.ValidationError(
                    f"Fichier trop volumineux ({upload.size // (1024 * 1024)} Mo) : "
                    f"la taille maximale est de {MAX_UPLOAD_SIZE // (1024 * 1024)} Mo.")
        elif not data["public_assembly"]:
            raise forms.ValidationError(
                "Ajoutez un fichier, ou choisissez un assemblage public de l'espèce.")

        return data

    def chosen_species(self, data):
        if data["species_mode"] == "existing":
            name = data.get("species", "").strip()
            if not Record.objects.filter(scientific_name=name).exists():
                raise forms.ValidationError("Veuillez sélectionner une espèce.")
            return name

        # "Hypsibius_exemplaris" is the same species as "Hypsibius exemplaris"
        name = " ".join(data.get("new_species_name", "").replace("_", " ").split())
        if not name:
            raise forms.ValidationError("Indiquez le nom scientifique de la nouvelle espèce.")
        if not SPECIES_NAME.fullmatch(name):
            raise forms.ValidationError(
                "Le nom scientifique ne peut contenir que des lettres, des chiffres, "
                "des espaces, des points et des tirets.")
        if Record.objects.filter(scientific_name__iexact=name).exists():
            raise forms.ValidationError(
                "Cette espèce existe déjà dans TardiGen : choisissez « Espèce déjà existante ».")
        return name

    def studied_genes(self):
        """Filled "Gènes étudiés" rows, as dictionaries (empty rows are skipped)."""
        try:
            total = min(int(self.data.get("studied_genes-TOTAL_FORMS", 0)), 20)
        except ValueError:
            total = 0

        genes = []
        for index in range(total):
            prefix = f"studied_genes-{index}-"
            gene = {
                "gene_name": self.data.get(prefix + "gene_name", "").strip()[:100],
                "observed_role": self.data.get(prefix + "observed_role", "").strip()[:500],
                "reference": self.data.get(prefix + "reference", "").strip()[:200],
            }
            if not any(gene.values()):
                continue

            label = f"Gène étudié n° {index + 1} : "
            if not gene["gene_name"]:
                raise forms.ValidationError(label + "indiquez le nom du gène.")
            if not gene["observed_role"]:
                raise forms.ValidationError(label + "indiquez le rôle observé.")
            if gene["reference"] and not DOI_OR_PMID.match(gene["reference"]):
                raise forms.ValidationError(label + "la référence doit être un DOI ou un PMID.")
            genes.append(gene)
        return genes

    @staticmethod
    def chosen_public_assembly(data):
        """(source, identifier, accession) of the public assembly, or None."""
        accession = data.get("assembly_accession", "").strip().upper()
        source = data.get("assembly_source", "").strip().upper()
        identifier = data.get("assembly_identifier", "").strip()

        # Chosen in the search results (Ensembl is queried by species name)
        if source in PUBLIC_SOURCES and identifier:
            return source, identifier, accession or identifier

        if not accession:
            return None

        source = source_of_accession(accession)
        if source is None:
            raise forms.ValidationError(
                "Numéro d'assemblage non reconnu : utilisez un numéro NCBI (GCA_… ou GCF_…) "
                "ou NGDC (GWH…), ou choisissez un assemblage dans la recherche.")
        return source, accession, accession
