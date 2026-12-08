from django.urls import path

from . import comparison_views as views

app_name = "species_import"

urlpatterns = [
    path("especes/rechercher/", views.SearchSpeciesView.as_view(), name="search_species"),
    path("especes/ajouter/", views.AddSpeciesView.as_view(), name="add_from_search"),
    path("especes/statut/", views.SpeciesStatusView.as_view(), name="species_status"),
    path("especes/<str:assembly_id>/actualiser/", views.RefreshSpeciesView.as_view(), name="refresh"),
]
