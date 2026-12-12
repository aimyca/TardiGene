import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.shortcuts import redirect, render, get_object_or_404
from django.urls import reverse
from django.http import Http404, JsonResponse
from django.views.decorators.http import require_GET, require_POST
from django.db.models import Q, Count
from django.db.utils import OperationalError

from .models import Record, Gene, Assembly
from .comparison import CRITERIA, to_mb
from .bioinformatics import analysis
from .gene_sheet import STRAND_LABELS, build_gene_sheet
from .genes_of_interest.catalog import GENES_OF_INTEREST, STRESS_CATEGORIES, category_slug, search_genes
from .genes_of_interest.genomes import blast_label
from .genes_of_interest.results import (
    catalogue_with_detection, load_detection_results, species_report,
)
from django.core.paginator import Paginator

from django.contrib import messages
from django.contrib.auth.decorators import login_required

from . import contributions, species_preparation
from .accounts_views import is_moderator
from .bioinformatics.comparison_pipeline import importer
from .contributions import ImportRefused, save_contribution, save_uploaded_file
from .import_forms import NGDC_ACCESSION, ImportForm
from .web.gbif import gbif_taxonomy
from .web.wikipedia import split_source, wikipedia_summary, species_summary, source_label



# Home page. The search bar sends ?scope=species|gene|all&q=...: species go to
# the species list, genes and "Tout" to the gene list.
def index(request):
    q = request.GET.get("q", "").strip()
    if q:
        target = "species_list" if request.GET.get("scope") == "species" else "gene_list"
        return redirect(reverse(target) + "?" + urlencode({"q": q}))
    return render(request, "tardigene/home.html")


# Liste des espèces
def species_list(request):
    q = request.GET.get("q", "").strip()
    species_name = request.GET.get("species", "")

    species = Record.objects.all().order_by("scientific_name")

    if q:
        species = species.filter(scientific_name__icontains=q)

    selected_species = None

    if species_name:
        selected_species = species.filter(
            scientific_name=species_name
        ).first()

    if selected_species is None:
        selected_species = species.first()

    return render(request, "tardigene/species_list.html", {
        "species_list": species,
        "selected_species": selected_species,
        "q": q,
    })


# Détails d'une espèce
# Without ?species=, the page shows the first species of the catalogue
# (same order as the species list), or the species list if there is none
def species_detail(request):
    species_name = request.GET.get("species", "").strip()

    if not species_name:
        first = Record.objects.order_by("scientific_name").first()
        if first is None:
            return redirect("species_list")
        return redirect(reverse("species_detail") + "?" + urlencode({"species": first.scientific_name}))

    # scientific_name is not unique in the model: take the first record
    species = Record.objects.filter(scientific_name__iexact=species_name).order_by("pk").first()
    if species is None:
        raise Http404("Espèce inconnue")
    assemblies = list(species.assemblies.order_by("id"))
    for item in assemblies:
        item.genome_size_mb = to_mb(item.genome_size)

    results = load_detection_results()
    description, description_source = split_source(species.description)

    return render(request, "tardigene/species_detail.html", {
        "species": species,
        "description": description,
        "description_source": description_source,
        "assemblies": assemblies,
        "assembly": assemblies[0] if assemblies else None,
        "species_name": species_name,
        "goi_detection_available": results is not None,
        "goi_rows": species_report(results, species_name),
        "goi_thresholds": results["thresholds"] if results else None,
        "studied_genes": contributions.studied_genes_of(species.scientific_name),
        "preparation": species_preparation.describe(species.scientific_name),
        "blast_database": blast_label(species.scientific_name),
        "annotated_genes": Gene.objects.filter(assembly__species=species).count(),
        "has_ncbi_assembly": contributions.ncbi_assembly_of(species.scientific_name) is not None,
        "user_is_moderator": is_moderator(request.user),
    })


# Liste des gènes

def gene_list(request):
    q = request.GET.get("q", "").strip()

    genes = Gene.objects.all().order_by("gene_id")

    # Search by name, identifier, protein accession or species
    if q:
        genes = genes.filter(
            Q(gene_name__icontains=q) |
            Q(gene_id__icontains=q) |
            Q(protein_accession__icontains=q) |
            Q(assembly__species__scientific_name__icontains=q)
        )

    page_number = request.GET.get("page")
    # page=0 or a negative page goes to the first page, not the last one
    if page_number and page_number.lstrip("-").isdigit() and int(page_number) < 1:
        page_number = 1
    page = Paginator(genes, 50).get_page(page_number)

    # Genes of interest (first page only): the whole catalogue without search,
    # otherwise only the genes whose name, type or documented species match
    goi_genes = []
    if page.number == 1:
        goi_genes = search_genes(q) if q else list(GENES_OF_INTEREST)
    show_goi = bool(goi_genes)
    goi_results = load_detection_results() if show_goi else None

    return render(request, "tardigene/gene_list.html", {
        "genes": page,
        "page": page,
        "q": q,
        "show_genes_of_interest": show_goi,
        "goi_detection_available": goi_results is not None,
        "goi_rows": catalogue_with_detection(goi_results, genes=goi_genes) if show_goi else [],
        "goi_thresholds": goi_results["thresholds"] if goi_results else None,
        # One filter tab per stress category present in the displayed genes
        "goi_categories": [
            {"label": category, "slug": category_slug(category)}
            for category in STRESS_CATEGORIES
            if any(gene.category == category for gene in goi_genes)
        ],
        # Species with a detail page (a BLAST database name may not be in the catalogue)
        "known_species": set(Record.objects.values_list("scientific_name", flat=True)) if show_goi else set(),
        # Species whose name matches the search (link shown above the genes)
        "matching_species": list(
            Record.objects.filter(scientific_name__icontains=q)
            .order_by("scientific_name").values_list("scientific_name", flat=True)
        ) if q else [],
    })

# Détails d'un gène
def gene_detail(request, gene_id):
    gene = get_object_or_404(Gene, pk=gene_id)

    # Only the values that exist, plus one list of what is missing
    context = {"gene": gene}
    context.update(build_gene_sheet(gene))

    return render(request, "tardigene/gene_detail.html", context)


# Résultats OrthoFinder (familles de gènes)
def orthogroup_data():

    try:
        from .models import OrthogroupMember
        counts = list(
            OrthogroupMember.objects
            .values("orthogroup_id", "species__scientific_name")
            .annotate(n=Count("id"))
        )
    except (ImportError, OperationalError):
        # Tables pas encore créées : la section reste vide
        return {"species": [], "rows": []}

    species = sorted({c["species__scientific_name"] for c in counts})
    position = {s: i for i, s in enumerate(species)}
    table = {}
    for c in counts:
        row = table.setdefault(c["orthogroup_id"], [0] * len(species))
        row[position[c["species__scientific_name"]]] = c["n"]

    return {"species": species, "rows": sorted(table.items())}

# Comparaison des espèces

def comparison(request):
    records = Record.objects.all().order_by("scientific_name")

    assemblies = (
        Assembly.objects
        .select_related("species")
        .order_by("species__scientific_name", "id")
    )

    def clean_number(value):
        if value is None or value == "" or value == "NA":
            return None
        return value

    species_data = [
        {
            "name": record.scientific_name,
            "taxonomy": record.taxonomy,
        }
        for record in records
    ]

    assembly_data = [
        {
            "id": assembly.id,
            "species": assembly.species.scientific_name,
            "classe": assembly.classe,
            "genes": clean_number(assembly.genes),
            "proteins": clean_number(assembly.proteins),
            "gc": clean_number(assembly.gc),
            "n50": clean_number(assembly.n50),
            "busco": clean_number(assembly.busco),
            "genome_size_mb": to_mb(assembly.genome_size),
            "gene_density": clean_number(assembly.gene_density),
            "n50_mb": to_mb(assembly.n50),       
        }
        for assembly in assemblies
    ]

    return render(request, "tardigene/comparison.html", {
        "species_data": species_data,
        "assembly_data": assembly_data,
        "criteria": CRITERIA,
        "ortho_data": orthogroup_data(),
    })


# Analyse des séquences (BLASTn et MAFFT)

# BLAST writes the strand of the target as "plus" / "minus": shown with the
# same labels as on the gene page ("+ (sens direct)", "− (sens inverse)")
BLAST_STRANDS = {"plus": "+", "minus": "-"}


def blast_strand_label(sstrand):
    strand = BLAST_STRANDS.get((sstrand or "").strip().lower())
    return STRAND_LABELS.get(strand, sstrand or "—")


def _fasta_from_request(request, text_field, file_field):
    """Récupère le FASTA collé dans la zone de texte, ou celui du fichier envoyé."""
    uploaded = request.FILES.get(file_field)

    if uploaded:
        if uploaded.size > analysis.MAX_UPLOAD_BYTES:
            raise ValueError("Fichier trop volumineux (10 Mo maximum).")
        text = uploaded.read().decode("utf-8", errors="replace")
    else:
        text = request.POST.get(text_field, "").strip()

    # A sequence pasted without a ">" header line gets one
    if text and not text.lstrip().startswith(">"):
        text = ">sequence\n" + text
    return text


def sequence_analysis(request):
    databases = analysis.list_blast_databases()
    tool = request.POST.get("tool", "blast") if request.method == "POST" else "blast"

    genome = request.GET.get("genome", "")

    context = {
        "databases": databases,
        "form": request.POST,
        "selected_databases": request.POST.getlist("databases") or ([genome] if genome in databases else []),
        "active_tab": "mafft" if tool == "mafft" else "blast",
        "blast_submitted": request.method == "POST" and tool == "blast",
    }

    if request.method == "POST":
        try:
            if tool == "blast_to_mafft":

                context["active_tab"] = "mafft"

                fasta = request.session.get("blast_query")
                hits = request.session.get("blast_hits", [])

                if not fasta or not hits:
                    raise ValueError("Aucun résultat BLAST disponible.")

                try:
                    selected_indices = [
                        int(index)
                        for index in request.POST.getlist("selected_hits")
                    ]
                except ValueError:
                    raise ValueError("Sélection de hits invalide.")

                if any(index < 0 or index >= len(hits)
                       for index in selected_indices):
                    raise ValueError("Sélection de hits invalide.")

                selected_hits = [
                    hits[index]
                    for index in dict.fromkeys(selected_indices)
                ]

                mafft_fasta = analysis.prepare_blast_mafft(
                    fasta,
                    selected_hits
                )

                context["form"] = {
                    "mafft_sequences": mafft_fasta
                }

            elif tool == "mafft":
                fasta = _fasta_from_request(request, "mafft_sequences", "mafft_file")
                context["alignment"], context["alignment_fasta"] = (
                    analysis.run_mafft_alignment(fasta)
                )

            else:
                fasta = _fasta_from_request(request, "blast_sequence", "blast_file")

                try:
                    parameters = {
                        "evalue": float(request.POST.get("evalue") or 1e-5),
                        "max_target_seqs": int(request.POST.get("max_target_seqs") or 10),
                        "perc_identity": float(request.POST.get("perc_identity") or 0),
                        "task": request.POST.get("task") or "blastn",
                    }
                except ValueError:
                    raise ValueError("Paramètres BLAST invalides.")

                selected = {
                    name: databases[name]
                    for name in request.POST.getlist("databases")
                    if name in databases
                }

                hits = analysis.run_blast_search(fasta, selected, **parameters)
                for hit in hits:
                    hit["strand_label"] = blast_strand_label(hit.get("sstrand"))
                context["blast_hits"] = hits
                context["blast_done"] = True
                request.session["blast_query"] = fasta
                request.session["blast_hits"] = hits

        except (ValueError, RuntimeError, FileNotFoundError) as error:
            context[context["active_tab"] + "_error"] = str(error)

    return render(request, "tardigene/sequence_analysis.html", context)

# Importation des données
# A moderator's import is added to TardiGen at once; other contributors'
# imports wait for a moderator (see contributions.py)
@login_required(login_url="login")
def import_data(request):
    user_is_moderator = is_moderator(request.user)
    form = ImportForm()

    if request.method == "POST":
        form = ImportForm(request.POST, request.FILES)
        if form.is_valid():
            if save_import(request, form.cleaned_data, user_is_moderator):
                return redirect("import_data")
        else:
            messages.error(request, " ".join(
                error for errors in form.errors.values() for error in errors))

    return render(request, "tardigene/import_data.html", {
        "species_list": Record.objects.all().order_by("scientific_name"),
        "user_is_moderator": user_is_moderator,
        "form_data": request.POST if request.method == "POST" else {},
    })


def save_import(request, data, user_is_moderator):
    """Save one import; returns False (with an error message) if it is refused."""
    upload = data.get("biological_file")
    file_path = save_uploaded_file(upload, data["species_name"]) if upload else None

    try:
        if user_is_moderator:
            assembly, stats = contributions.add_to_catalogue(data, file_path)
            save_contribution(data, file_path, request.user, "valid", stats)
            preparation = contributions.prepare_genome(
                data["species_name"], data["data_type"], file_path, assembly)
            added = f" (assemblage {assembly.id})" if assembly else ""
            messages.success(request, f"Ajouté à TardiGen : {data['species_name']}{added}."
                                      + preparation_message(preparation))
        else:
            stats = contributions.file_statistics(file_path, data["data_type"]) if file_path else None
            save_contribution(data, file_path, request.user, "pending", stats)
            messages.success(request, "Merci ! Votre contribution a été enregistrée : "
                                      "elle sera ajoutée après la vérification d'un modérateur.")
        return True

    except ImportRefused as error:
        if file_path:
            file_path.unlink(missing_ok=True)
        messages.error(request, str(error))
        return False


def preparation_message(preparation):
    """End of the success message, about the genome prepared for BLAST."""
    if preparation and preparation.get("status") == "running":
        return " Le génome est en cours de préparation pour le BLAST (quelques minutes)."
    if preparation and preparation.get("status") == "unavailable":
        return " Aucun génome téléchargeable : le BLAST ne sera pas disponible pour cette espèce."
    return ""


# Pending imports, for moderators
@login_required(login_url="login")
def moderation_contributions(request):
    if not is_moderator(request.user):
        messages.error(request, "Cette page est réservée aux modérateurs.")
        return redirect("home")

    if request.method == "POST":
        contribution_id = request.POST.get("contribution", "")
        try:
            if request.POST.get("action") == "validate":
                assembly = contributions.validate_contribution(contribution_id, request.user)
                contribution = contributions.load_contribution(contribution_id)
                added = f" (assemblage {assembly.id})" if assembly else ""
                preparation = species_preparation.read_status(contribution["species"])
                messages.success(request, f"Contribution validée : {contribution['species']}{added}."
                                          + preparation_message(preparation))
            elif request.POST.get("action") == "refuse":
                contributions.refuse_contribution(contribution_id, request.user,
                                                  request.POST.get("comment", ""))
                messages.success(request, "Contribution refusée.")
        except ImportRefused as error:
            messages.error(request, str(error))
        return redirect("moderation_contributions")

    every_contribution = contributions.list_contributions()
    return render(request, "tardigene/accounts/contributions.html", {
        "pending": [c for c in every_contribution if c["status"] == "pending"],
        "decided": [c for c in every_contribution if c["status"] != "pending"][:20],
    })


# Prepare (again) the genome of a species for BLAST, for moderators
@login_required(login_url="login")
@require_POST
def prepare_species_genome(request):
    species_name = request.POST.get("species", "").strip()
    target = reverse("species_detail") + "?" + urlencode({"species": species_name})

    if not is_moderator(request.user):
        messages.error(request, "Seuls les modérateurs peuvent préparer un génome.")
        return redirect(target)
    if not Record.objects.filter(scientific_name=species_name).exists():
        raise Http404("Espèce inconnue")

    previous = species_preparation.read_status(species_name) or {}
    genes_only = request.POST.get("genes_only") == "1"
    preparation = species_preparation.start_preparation(
        species_name,
        accession=contributions.ncbi_assembly_of(species_name),
        genome_file=previous.get("genome"),
        genes_only=genes_only,
    )
    if preparation and preparation.get("status") == "running":
        messages.success(request, "Import de la liste des gènes lancé." if genes_only
                         else "Préparation du génome lancée : elle prend quelques minutes.")
    else:
        messages.error(request, (preparation or {}).get("message", "Aucun génome à préparer."))
    return redirect(target)


# Progress of the genome preparation, read by species_preparation.js
@require_GET
def preparation_status(request):
    species_name = request.GET.get("species", "").strip()
    if not Record.objects.filter(scientific_name=species_name).exists():
        return JsonResponse({"error": "Espèce inconnue."}, status=404)
    return JsonResponse(species_preparation.describe(species_name))


# Search the assemblies of a species in NCBI and Ensembl Metazoa,
# or an NGDC-CNCB assembly from its accession (GWH...)
@login_required(login_url="login")
@require_GET
def search_public_assemblies(request):
    query = request.GET.get("q", "").strip()
    if not query:
        return JsonResponse({"error": "Indiquez un nom d'espèce."}, status=400)

    if NGDC_ACCESSION.match(query.upper()):
        found = importer.search(None, query.upper())
    else:
        found = importer.search(query)

    source_codes = importer.SOURCE_CODES

    results = []
    for assembly in found["assemblies"]:
        source = source_codes.get(assembly.get("source"), "NCBI")
        accession = assembly.get("accession") or ""
        identifier = accession
        if source == "ENSEMBL":
            identifier = (assembly.get("extra") or {}).get("ensembl_species") or accession
        results.append({
            "source": source,
            "source_label": assembly.get("source"),
            "identifier": identifier,
            "accession": accession,
            "species": assembly.get("species") or "",
            "assembly_name": assembly.get("assembly_name") or "",
            "assembly_level": assembly.get("assembly_level") or "",
            "already_added": contributions.same_assembly_id(accession) is not None,
        })

    return JsonResponse({"results": results, "errors": found["errors"]})

# Historique des contributions
@login_required(login_url="login")
def history(request):
    # Moderators see every contribution, the others only their own
    username = None if is_moderator(request.user) else request.user.get_username()
    every_contribution = contributions.list_contributions(username)

    query = request.GET.get("q", "").strip().lower()
    status = request.GET.get("status", "")
    data_type = request.GET.get("data_type", "")
    date_from = request.GET.get("date_from", "")
    date_to = request.GET.get("date_to", "")

    def matches(contribution):
        searched = " ".join(str(contribution.get(key) or "") for key in
                            ("species", "filename", "contributor_name", "origin", "institution"))
        day = contribution["date"].date().isoformat()
        return ((not query or query in searched.lower())
                and (not status or contribution["status"] == status)
                and (not data_type or contribution.get("data_type") == data_type)
                and (not date_from or day >= date_from)
                and (not date_to or day <= date_to))

    shown = [contribution for contribution in every_contribution if matches(contribution)]
    return render(request, "tardigene/history.html", {
        "contributions": shown,
        "stats": {
            "total": len(every_contribution),
            "pending": sum(1 for c in every_contribution if c["status"] == "pending"),
            "valid": sum(1 for c in every_contribution if c["status"] == "valid"),
        },
    })


# Page d'aide
def help_page(request):
    return render(request, "tardigene/help.html")

# VÉRIFICATION DES ESPECES DEJA EXISTANTES
@require_GET
def check_species_exists(request):
    scientific_name = request.GET.get("name", "").strip()

    if not scientific_name:
        return JsonResponse({
            "error": "Nom scientifique manquant."
        }, status=400)

    exists = Record.objects.filter(
        scientific_name__iexact=scientific_name
    ).exists()

    return JsonResponse({
        "exists": exists
    })

# Taxonomy of a new species, filled in the import form (GBIF)
@login_required(login_url="login")
@require_GET
def species_taxonomy(request):
    name = request.GET.get("name", "").strip()
    if not name:
        return JsonResponse({"error": "Nom scientifique manquant."}, status=400)

    try:
        taxonomy = gbif_taxonomy(name)
    except Exception:
        return JsonResponse({"error": "GBIF ne répond pas pour le moment."}, status=502)

    if taxonomy is None:
        return JsonResponse({"found": False})
    return JsonResponse({"found": True, **taxonomy})

# Description of a new species, filled in the import form (Wikipedia)
@login_required(login_url="login")
@require_GET
def species_description(request):
    name = request.GET.get("name", "").strip()
    if not name:
        return JsonResponse({"error": "Nom scientifique manquant."}, status=400)

    try:
        summary = species_summary(name)
    except Exception:
        return JsonResponse({"error": "Wikipédia et GBIF ne répondent pas pour le moment."}, status=502)

    if summary is None:
        return JsonResponse({"found": False})
    return JsonResponse({"found": True, **summary})

# VÉRIFICATION DES ACCESSIONS NCBI
@require_GET
def check_ncbi_accession(request):
    accession = request.GET.get("accession", "").strip().upper()

    if not re.fullmatch(r"GC[AF]_[0-9]{9}\.[0-9]+", accession):
        return JsonResponse({
            "valid": False,
            "message": "Numéro d'accession invalide."
        }, status=400)

    url = (
        "https://api.ncbi.nlm.nih.gov/datasets/v2/"
        f"genome/accession/{accession}/dataset_report"
    )

    try:
        ncbi_request = Request(
            url,
            headers={"Accept": "application/json"}
        )

        with urlopen(ncbi_request, timeout=10) as response:
            data = json.load(response)

    except HTTPError as error:
        if error.code == 404:
            return JsonResponse({
                "valid": False,
                "message": "Accession introuvable dans NCBI."
            })

        return JsonResponse({
            "error": "Vérification NCBI indisponible."
        }, status=503)

    except (URLError, TimeoutError, ValueError):
        return JsonResponse({
            "error": "Impossible de contacter NCBI."
        }, status=503)

    reports = data.get("reports", [])

    report = next(
        (
            item for item in reports
            if item.get("accession", "").upper() == accession
        ),
        None
    )

    if report is None:
        if not reports:
            return JsonResponse({
                "valid": False,
                "message": "Accession introuvable dans NCBI."
            })

        return JsonResponse({
            "error": "Réponse NCBI inattendue."
        }, status=502)

    organism = report.get("organism") or {}
    # The NCBI API v2 answers in snake_case (organism_name); older answers used camelCase
    assembly_info = report.get("assembly_info") or report.get("assemblyInfo") or {}

    return JsonResponse({
        "valid": True,
        "accession": report["accession"],
        "scientific_name": organism.get("organism_name") or organism.get("organismName", ""),
        "assembly_name": assembly_info.get("assembly_name") or assembly_info.get("assemblyName", "")
    })


# Publications (PubMed) linked to a public assembly, to fill the import form
@login_required(login_url="login")
@require_GET
def assembly_publications(request):
    import requests
    from .web.publications import assembly_pmids

    try:
        pmids = assembly_pmids(request.GET.get("accession", ""))
    except (requests.RequestException, ValueError):
        return JsonResponse({"error": "NCBI ne répond pas pour le moment."}, status=502)
    return JsonResponse({"pmids": pmids})
