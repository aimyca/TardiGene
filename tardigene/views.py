import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.shortcuts import redirect, render, get_object_or_404
from django.urls import reverse
from django.http import Http404, JsonResponse
from django.views.decorators.http import require_GET
from django.db.models import Q, Count
from django.db.utils import OperationalError

from .models import Record, Gene, Assembly
from .comparison import CRITERIA, to_mb
from .bioinformatics import analysis
from .gene_sheet import STRAND_LABELS, build_gene_sheet
from .genes_of_interest.catalog import GENES_OF_INTEREST, STRESS_CATEGORIES, category_slug, search_genes
from .genes_of_interest.results import (
    catalogue_with_detection, load_detection_results, species_report,
)
from django.core.paginator import Paginator

from django.contrib.auth.decorators import login_required



# Page d'accueil
# The search bar sends ?scope=species|gene|all&q=...: species go to the
# species list, genes and "Tout" to the gene list (which also links to the
# matching species)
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
    species = Record.objects.filter(scientific_name=species_name).order_by("pk").first()
    if species is None:
        raise Http404("Espèce inconnue")
    assemblies = list(species.assemblies.order_by("id"))
    for item in assemblies:
        item.genome_size_mb = to_mb(item.genome_size)

    results = load_detection_results()
    return render(request, "tardigene/species_detail.html", {
        "species": species,
        "assemblies": assemblies,
        "assembly": assemblies[0] if assemblies else None,
        "species_name": species_name,
        "goi_detection_available": results is not None,
        "goi_rows": species_report(results, species_name),
        "goi_thresholds": results["thresholds"] if results else None,
    })


# Liste des gènes

def gene_list(request):
    q = request.GET.get("q", "").strip()

    # Récupérer les gènes de la base SQLite
    genes = Gene.objects.all().order_by("gene_id")

    # Filtrer par nom, identifiant ou accession
    if q:
        genes = genes.filter(
            Q(gene_name__icontains=q) |
            Q(gene_id__icontains=q) |
            Q(protein_accession__icontains=q)
        )

    # 50 gènes par page
    page = Paginator(genes, 50).get_page(request.GET.get("page"))

    # Genes of interest (first page only): the whole catalogue without search,
    # otherwise only the genes whose name, type or documented species match
    goi_genes = []
    if page.number == 1:
        goi_genes = search_genes(q) if q else list(GENES_OF_INTEREST)
    show_goi = bool(goi_genes)
    goi_results = load_detection_results() if show_goi else None

    # Envoyer les données au template HTML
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
        return uploaded.read().decode("utf-8", errors="replace")

    return request.POST.get(text_field, "").strip()


def sequence_analysis(request):
    databases = analysis.list_blast_databases()
    tool = request.POST.get("tool", "blast") if request.method == "POST" else "blast"

    context = {
        "databases": databases,
        "form": request.POST,
        "selected_databases": request.POST.getlist("databases"),
        "active_tab": "mafft" if tool == "mafft" else "blast",
    }

    if request.method == "POST":
        try:
            if tool == "blast_to_mafft":

                context["active_tab"] = "mafft"

                fasta = request.session.get("blast_query")
                hits = request.session.get("blast_hits", [])

                if not fasta or not hits:
                    raise ValueError("Aucun résultat BLAST disponible.")

                selected_indices = [
                    int(index)
                    for index in request.POST.getlist("selected_hits")
                ]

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

@login_required(login_url="login")

# Importation des données
def import_data(request):
    species = Record.objects.all().order_by("scientific_name")

    return render(request, "tardigene/import_data.html", {
        "species_list": species,
    })

# Historique des contributions
def history(request):
    return render(request, "tardigene/history.html")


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
    assembly_info = report.get("assemblyInfo") or {}

    return JsonResponse({
        "valid": True,
        "accession": report["accession"],
        "scientific_name": organism.get("organismName", ""),
        "assembly_name": assembly_info.get("assemblyName", "")
    })
