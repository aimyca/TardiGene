"""
What happens when the import form is sent.

Moderators add the data to TardiGen at once. Other contributors' imports are
kept as "pending" until a moderator validates or refuses them. Once an import
is added, the genome of the species is prepared for BLAST in the background.

Until the Contribution table exists, each import is written as a JSON file in
data/imports/contributions/ and its biological file in data/imports/files/
(the data/ folder is not tracked by git).
"""

import json
import re
from datetime import datetime

from django.conf import settings
from django.db import transaction

from .bioinformatics.comparison_pipeline import importer
from .bioinformatics.file_statistics import STAT_FIELDS, collect_statistics, gene_density
from .gene_import import import_genes, import_genes_csv, read_genes_csv
from .genes_of_interest import genomes
from .models import Assembly, Record
from .species_preparation import start_preparation
from .templatetags.number_tags import thousands

IMPORT_DIR = settings.BASE_DIR / "data" / "imports"
FILES_DIR = IMPORT_DIR / "files"
RECORDS_DIR = IMPORT_DIR / "contributions"

# Form field (data_type) -> argument of collect_statistics()
STATISTICS_ARGUMENT = {"genome": "genome", "annotation": "annotation", "protein": "proteins"}


class ImportRefused(Exception):
    """An import that cannot be done; the message is shown to the user."""


def safe_name(text):
    """Text usable in a file name: letters, digits, dots, dashes and underscores."""
    return re.sub(r"[^A-Za-z0-9._-]+", "_", text).strip("_") or "fichier"


def save_uploaded_file(upload, species_name):
    """Copy the uploaded file to data/imports/files/ and return its path."""
    FILES_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = FILES_DIR / f"{timestamp}_{safe_name(species_name)}_{safe_name(upload.name)}"
    with open(path, "wb") as destination:
        for chunk in upload.chunks():
            destination.write(chunk)
    return path


def file_statistics(path, data_type):
    """
    Statistics of an uploaded file (genome, annotations or proteins).

    Also checks the file: an invalid file raises ImportRefused with the reason.
    A gene table (CSV) has no statistics: returns None.
    """
    if data_type == "csv":
        try:
            read_genes_csv(path)
        except ValueError as error:
            raise ImportRefused(f"Tableau de gènes : {error}")
        return None

    argument = STATISTICS_ARGUMENT.get(data_type)
    if argument is None:
        return None

    stats = collect_statistics(**{argument: path})
    if stats["errors"]:
        raise ImportRefused(stats["errors"][0])
    return stats


def same_assembly_id(accession):
    """
    Assembly already in TardiGen that is the same genome as this accession, or None.

    GenBank (GCA_) and RefSeq (GCF_) numbers with the same digits are one genome:
    GCA_019649055.1 and GCF_019649055.1 must not be added twice.
    """
    if Assembly.objects.filter(id=accession).exists():
        return accession
    if accession[:4] in ("GCA_", "GCF_"):
        twin = ("GCF_" if accession.startswith("GCA_") else "GCA_") + accession[4:]
        if Assembly.objects.filter(id=twin).exists():
            return twin
    return None


def import_assembly_id(species_name):
    """Assembly that receives the statistics of files without a public assembly."""
    return "import_" + safe_name(species_name).lower()


def add_file_statistics(assembly_id, record, stats):
    """Fill the missing values of an assembly with the statistics computed from a file."""
    assembly, _ = Assembly.objects.get_or_create(id=assembly_id, defaults={"species": record})
    for field in STAT_FIELDS:
        if getattr(assembly, field) is None and stats.get(field) is not None:
            setattr(assembly, field, stats[field])
    assembly.gene_density = gene_density(assembly.genes, assembly.genome_size)
    assembly.save()
    return assembly


@transaction.atomic
def add_to_catalogue(data, file_path):
    """
    Add an import to TardiGen (moderators only).

    The public assembly, if any, is read in its database (NCBI, Ensembl, NGDC);
    the uploaded file then completes the values the database does not give.
    """
    species_name = data["species_name"]
    record = importer.get_record(species_name)

    if data["species_mode"] == "new":
        record.taxonomy = record.taxonomy or data.get("new_species_taxonomy", "")
        record.description = record.description or data.get("new_species_description", "")
        record.save()

    assembly = None
    if data["public_assembly"]:
        source, identifier, accession = data["public_assembly"]
        try:
            assembly = importer.add(source, identifier, species_name=species_name,
                                    assembly_id=same_assembly_id(accession) or accession)
        except ValueError as error:
            # Raised by the statistics parsers, already in French
            raise ImportRefused(f"{source} : {error}")
        except Exception:
            raise ImportRefused(
                f"Impossible de lire l'assemblage {accession} dans {source} "
                f"(base injoignable ou assemblage introuvable). Réessayez plus tard.")

    stats = None
    if file_path:
        stats = file_statistics(file_path, data["data_type"])
        if stats:
            target_id = assembly.id if assembly else import_assembly_id(species_name)
            assembly = add_file_statistics(target_id, record, stats)
        if data["data_type"] == "annotation":
            try:
                import_genes(assembly, file_path)
            except ValueError:
                pass  # statistics are kept even if no gene line can be read
        if data["data_type"] == "csv":
            # Genes without a public assembly go to the species' import assembly
            if assembly is None:
                assembly, _ = Assembly.objects.get_or_create(
                    id=import_assembly_id(species_name), defaults={"species": record})
            try:
                import_genes_csv(assembly, file_path)
            except ValueError as error:
                raise ImportRefused(f"Tableau de gènes : {error}")

    return assembly, stats


def save_contribution(data, file_path, user, status, stats=None):
    """
    Keep a trace of the import (JSON file), until the Contribution table exists.

    status: "pending" (waiting for a moderator) or "valid" (added by a moderator).
    """
    RECORDS_DIR.mkdir(parents=True, exist_ok=True)
    now = datetime.now()

    contribution = {
        "created_at": now.isoformat(timespec="seconds"),
        "status": status,
        "user": user.get_username(),
        "reviewed_by": user.get_username() if status == "valid" else None,
        "contributor_name": data["contributor_name"],
        "contributor_email": data["contributor_email"],
        "institution": data.get("institution", ""),
        "species_mode": data["species_mode"],
        "species": data["species_name"],
        "new_species_taxonomy": data.get("new_species_taxonomy", ""),
        "new_species_description": data.get("new_species_description", ""),
        "public_assembly": list(data["public_assembly"]) if data["public_assembly"] else None,
        "data_type": data["data_type"] if file_path else None,
        "file": str(file_path.relative_to(settings.BASE_DIR)) if file_path else None,
        "filename": data["biological_file"].name if data.get("biological_file") else None,
        "origin": data["origin"],
        "doi": data.get("doi", ""),
        "sharing_rights": data["sharing_rights"],
        "studied_genes": data.get("studied_genes", []),
        "statistics": {field: stats.get(field) for field in STAT_FIELDS} if stats else None,
    }

    path = RECORDS_DIR / f"{now:%Y%m%d-%H%M%S-%f}_{safe_name(data['species_name'])}.json"
    path.write_text(json.dumps(contribution, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


# GENOME PREPARATION

def ncbi_assembly_of(species_name):
    """First NCBI assembly (GCA_/GCF_) of a species in TardiGen, or None."""
    record = Record.objects.filter(scientific_name=species_name).order_by("pk").first()
    if record is None:
        return None
    for assembly_id in record.assemblies.order_by("id").values_list("id", flat=True):
        if genomes.is_ncbi_accession(assembly_id):
            return assembly_id
    return None


def prepare_genome(species_name, data_type=None, file_path=None, assembly=None):
    """
    Start the background preparation of the species' genome for BLAST.

    An uploaded genome is used first; otherwise the NCBI assembly is downloaded.
    Returns the preparation status, or None if the species is already ready.
    """
    genome_file = file_path if data_type == "genome" else None
    if genome_file is None and genomes.has_blast_db(species_name):
        return None  # already ready: nothing new to prepare

    accession = assembly.id if assembly and genomes.is_ncbi_accession(assembly.id) else None
    return start_preparation(species_name, accession=accession or ncbi_assembly_of(species_name),
                             genome_file=genome_file)


# MODERATION OF PENDING IMPORTS

STATUS_LABELS = {"pending": "En attente", "valid": "Validé", "bad": "Refusé"}
DATA_TYPE_LABELS = {
    "genome": "Génome (FASTA)",
    "protein": "Protéines (FASTA)",
    "annotation": "Annotations (GFF3 / GTF)",
    "csv": "Tableau de gènes (CSV)",
}


def record_path(contribution_id):
    """Path of a contribution file; refuses ids that could leave the folder."""
    if not re.fullmatch(r"[A-Za-z0-9._-]+", contribution_id or ""):
        raise ImportRefused("Contribution introuvable.")
    path = RECORDS_DIR / f"{contribution_id}.json"
    if not path.is_file():
        raise ImportRefused("Contribution introuvable.")
    return path


def load_contribution(contribution_id):
    contribution = json.loads(record_path(contribution_id).read_text(encoding="utf-8"))
    contribution["id"] = contribution_id
    return contribution


def update_contribution(contribution_id, **fields):
    path = record_path(contribution_id)
    contribution = json.loads(path.read_text(encoding="utf-8"))
    contribution.update(fields)
    path.write_text(json.dumps(contribution, ensure_ascii=False, indent=2), encoding="utf-8")


def list_contributions(username=None):
    """Every contribution, newest first; only those of one user if username is given."""
    contributions = []
    for path in sorted(RECORDS_DIR.glob("*.json"), reverse=True):
        try:
            contribution = json.loads(path.read_text(encoding="utf-8"))
            contribution["date"] = datetime.fromisoformat(contribution["created_at"])
        except (OSError, ValueError, KeyError, TypeError):
            continue  # unreadable file: skipped rather than breaking the page
        if username and contribution.get("user") != username:
            continue

        contribution["id"] = path.stem
        public_assembly = contribution.get("public_assembly")
        if contribution.get("filename"):
            contribution["data_type_label"] = DATA_TYPE_LABELS.get(contribution.get("data_type"), "—")
        elif public_assembly:
            contribution["filename"] = public_assembly[2]
            contribution["data_type_label"] = f"Assemblage public ({public_assembly[0]})"
        else:
            contribution["filename"] = "—"
            contribution["data_type_label"] = "—"
        contribution["status_label"] = STATUS_LABELS.get(contribution.get("status"), "")
        contribution["statistics_text"] = statistics_text(contribution.get("statistics"))
        contributions.append(contribution)
    return contributions


def statistics_text(statistics):
    """'57 300 pb · N50 30 000 pb · GC 60.0 %' for the moderation page."""
    if not statistics:
        return ""
    parts = []
    for field, template in (("genome_size", "{} pb"), ("n50", "N50 {} pb"), ("gc", "GC {} %"),
                            ("genes", "{} gènes"), ("proteins", "{} protéines")):
        if statistics.get(field) is not None:
            parts.append(template.format(thousands(statistics[field])))
    return " · ".join(parts)


def data_from_contribution(contribution):
    """Rebuild the form data of a saved contribution, as add_to_catalogue() expects it."""
    public_assembly = contribution.get("public_assembly")
    return {
        "species_name": contribution["species"],
        "species_mode": contribution["species_mode"],
        "new_species_taxonomy": contribution.get("new_species_taxonomy", ""),
        "new_species_description": contribution.get("new_species_description", ""),
        "public_assembly": tuple(public_assembly) if public_assembly else None,
        "data_type": contribution.get("data_type"),
    }


def validate_contribution(contribution_id, moderator):
    """Add a pending contribution to TardiGen; returns the assembly (or None)."""
    contribution = load_contribution(contribution_id)
    if contribution.get("status") != "pending":
        raise ImportRefused("Cette contribution a déjà été traitée.")

    file_path = None
    if contribution.get("file"):
        file_path = settings.BASE_DIR / contribution["file"]
        if not file_path.is_file():
            raise ImportRefused("Le fichier de cette contribution est introuvable sur le serveur.")

    data = data_from_contribution(contribution)
    assembly, stats = add_to_catalogue(data, file_path)

    update_contribution(
        contribution_id, status="valid", reviewed_by=moderator.get_username(),
        reviewed_at=datetime.now().isoformat(timespec="seconds"),
        statistics={field: stats.get(field) for field in STAT_FIELDS} if stats else None,
    )
    prepare_genome(data["species_name"], data["data_type"], file_path, assembly)
    return assembly


def refuse_contribution(contribution_id, moderator, comment=""):
    """Refuse a pending contribution; its uploaded file is deleted."""
    contribution = load_contribution(contribution_id)
    if contribution.get("status") != "pending":
        raise ImportRefused("Cette contribution a déjà été traitée.")

    if contribution.get("file"):
        (settings.BASE_DIR / contribution["file"]).unlink(missing_ok=True)

    update_contribution(
        contribution_id, status="bad", reviewed_by=moderator.get_username(),
        reviewed_at=datetime.now().isoformat(timespec="seconds"),
        review_comment=comment.strip()[:500],
    )


def reference_url(reference):
    """Link to a DOI (doi.org) or a PMID (PubMed), or None."""
    reference = reference.strip()
    doi = re.match(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)?(10\.\d{4,9}/\S+)$", reference, re.I)
    if doi:
        return "https://doi.org/" + doi.group(1)
    pmid = re.match(r"^(?:PMID:?\s*)?(\d{1,9})$", reference, re.I)
    if pmid:
        return f"https://pubmed.ncbi.nlm.nih.gov/{pmid.group(1)}/"
    return None


def french_date(iso_date):
    """'2026-12-09T22:14:36' -> '09/12/2026'."""
    try:
        return datetime.fromisoformat(iso_date).strftime("%d/%m/%Y")
    except ValueError:
        return ""


def studied_genes_of(species_name):
    """
    Genes studied by contributors for one species, from validated imports only.

    Reads the JSON files of data/imports/contributions/; when the Contribution
    table exists, only this function has to read the table instead.
    """
    genes = []
    for path in sorted(RECORDS_DIR.glob("*.json")):
        try:
            contribution = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue

        if contribution.get("status") != "valid":
            continue
        if contribution.get("species", "").lower() != species_name.lower():
            continue

        for gene in contribution.get("studied_genes", []):
            # No reference for the gene: the publication of the whole import
            reference = gene.get("reference") or contribution.get("doi", "")
            genes.append({
                "gene_name": gene.get("gene_name", ""),
                "observed_role": gene.get("observed_role", ""),
                "reference": reference,
                "reference_url": reference_url(reference) if reference else None,
                "contributor_name": contribution.get("contributor_name", ""),
                "date": french_date(contribution.get("created_at", "")),
            })
    return genes


# Copy the publication (DOI/PMID) given at import into the species record
_add_to_catalogue_without_reference = add_to_catalogue


def add_to_catalogue(data, *args, **kwargs):
    result = _add_to_catalogue_without_reference(data, *args, **kwargs)
    from .models import Record
    doi = (data.get("doi") or "").strip()
    if doi:
        Record.objects.filter(
            scientific_name__iexact=data["species_name"], references=""
        ).update(references=doi)
    return result
