"""
Pages pour ajouter une espèce à la comparaison (vues en classes Django).

    SearchSpeciesView   GET   chercher une espèce dans NCBI / Ensembl / NGDC
    AddSpeciesView      POST  ajouter l'assemblage choisi
    SpeciesStatusView   GET   tableau des assemblages enregistrés
    RefreshSpeciesView  POST  relire les statistiques d'un assemblage

Ajouter ou actualiser modifie la base : il faut être connecté, comme pour Importer.
"""
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import redirect, render
from django.views import View
from django.views.generic import ListView

from .bioinformatics.comparison_pipeline import importer
from .comparison_forms import SearchSpeciesForm
from .models import Assembly


class LoginRequired(LoginRequiredMixin):
    login_url = "login"


class SearchSpeciesView(LoginRequired, View):
    template_name = "tardigene/comparison/search_species.html"
    SESSION_KEY = "search_results"

    def get(self, request):
        form = SearchSpeciesForm(request.GET or None)
        context = {"form": form}
        if form.is_valid():
            found = importer.search(form.cleaned_data["species"],
                                    form.cleaned_data["ngdc_accession"] or None)
            results = [self.summarize(assembly) for assembly in found["assemblies"]]
            # Gardés en session pour retrouver l'assemblage choisi au clic sur « Ajouter »
            request.session[self.SESSION_KEY] = results
            context.update(results=results, errors=found["errors"],
                           already_added=set(Assembly.objects.values_list("id", flat=True)))
        return render(request, self.template_name, context)

    @staticmethod
    def summarize(assembly):
        """Garde seulement ce qui sert à l'affichage et à l'ajout (session légère)."""
        return {
            "source": assembly.get("source"),
            "species": assembly.get("species"),
            "accession": assembly.get("accession"),
            "assembly_name": assembly.get("assembly_name"),
            "assembly_level": assembly.get("assembly_level"),
            "ensembl_species": (assembly.get("extra") or {}).get("ensembl_species"),
        }


class AddSpeciesView(LoginRequired, View):
    http_method_names = ["post"]   # comme @require_POST

    def post(self, request):
        results = request.session.get(SearchSpeciesView.SESSION_KEY, [])
        try:
            assembly_info = results[int(request.POST["index"])]
        except (KeyError, ValueError, IndexError):
            messages.error(request, "Assemblage introuvable, relancez la recherche.")
            return redirect("species_import:search_species")
        try:
            assembly = importer.add_from_search(assembly_info)
        except Exception as error:
            messages.error(request, f"Impossible de lire les statistiques de "
                                    f"{assembly_info['accession']} : {error}")
            return redirect("species_import:search_species")
        messages.success(request, f"{assembly.species.scientific_name} ({assembly.id}) "
                                  f"ajouté à la comparaison.")
        return redirect("species_import:species_status")


class SpeciesStatusView(ListView):
    template_name = "tardigene/comparison/species_status.html"
    context_object_name = "assemblies"

    def get_queryset(self):
        return Assembly.objects.select_related("species").order_by("species__scientific_name", "id")


class RefreshSpeciesView(LoginRequired, View):
    http_method_names = ["post"]

    def post(self, request, assembly_id):
        try:
            importer.refresh(assembly_id)
            messages.success(request, f"Statistiques de {assembly_id} actualisées.")
        except Exception as error:
            messages.error(request, f"Impossible d'actualiser {assembly_id} : {error}")
        return redirect("species_import:species_status")
