
#parcours des pages d'ajout d'espece, sans internet : la recherche et la lecture des stats sont remplacees par des valeurs fixes
#Lancer : python manage.py test tardigene.tests_comparison_views

from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .bioinformatics.db_statistics import AssemblyStatistics
from .models import Assembly

SEARCH = {"assemblies": [{"source": "NCBI", "species": "Hypsibius exemplaris",
                          "accession": "GCA_002082055.1", "assembly_name": "nHd_3.1",
                          "assembly_level": "Scaffold", "extra": {}}],
          "errors": {}}
STATS = AssemblyStatistics(species_name="Hypsibius exemplaris", accession="GCA_002082055.1",
                           genome_size=104_154_999, n_sequences=1421, n50=342_180, gc=45.5)
PIPELINE = "tardigene.bioinformatics.comparison_pipeline"


class AddSpeciesPagesTests(TestCase):

    def setUp(self):
        user = User.objects.create_user("user@example.org", password="Mot-de-passe-1")
        self.client.force_login(user)

    @mock.patch(f"{PIPELINE}.fetch_statistics", return_value=STATS)
    @mock.patch(f"{PIPELINE}.search_external_databases", return_value=SEARCH)
    def test_rechercher_puis_ajouter(self, search, fetch):
        page = self.client.get(reverse("species_import:search_species"),
                               {"species": "Hypsibius exemplaris"})
        self.assertContains(page, "GCA_002082055.1")

        response = self.client.post(reverse("species_import:add_from_search"), {"index": 0})
        self.assertRedirects(response, reverse("species_import:species_status"))
        fetch.assert_called_once_with("NCBI", "GCA_002082055.1")
        assembly = Assembly.objects.get(id="GCA_002082055.1")
        self.assertEqual(assembly.n50, 342_180)
        self.assertEqual(assembly.species.scientific_name, "Hypsibius exemplaris")

        comparison = self.client.get(reverse("comparison"))
        self.assertContains(comparison, "Hypsibius exemplaris")

    def test_ajout_refuse_en_get(self):
        response = self.client.get(reverse("species_import:add_from_search"))
        self.assertEqual(response.status_code, 405)

    def test_connexion_obligatoire(self):
        self.client.logout()
        response = self.client.get(reverse("species_import:search_species"))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.get(reverse("species_import:species_status")).status_code, 200)
