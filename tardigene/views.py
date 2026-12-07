import json
import re
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from django.shortcuts import render, get_object_or_404
from django.http import JsonResponse
from django.views.decorators.http import require_GET
from django.db.models import Q, Count
from django.db.utils import OperationalError

from .models import Record, Gene, Assembly
from .comparison import CRITERIA, to_mb
from .bioinformatics import analysis
from django.core.paginator import Paginator

from django.contrib.auth.decorators import login_required



# Page d'accueil
def index(request):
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
def species_detail(request):
    return render(request, "tardigene/species_detail.html")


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

    # Envoyer les données au template HTML
    return render(request, "tardigene/gene_list.html", {
        "genes": page,
        "page": page,
        "q": q,
    })

# Détails d'un gène
def gene_detail(request, gene_id):
    gene = get_object_or_404(Gene, pk=gene_id)

    return render(request, "tardigene/gene_detail.html", {
        "gene": gene,
    })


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
            if tool == "mafft":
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

                context["blast_hits"] = analysis.run_blast_search(fasta, selected, **parameters)
                context["blast_done"] = True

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
