"""
TardiGene - Import des résultats OrthoFinder dans la base
=========================================================

Lit les résultats produits par orthofinder.py (dossier Results_xxx)
et les enregistre dans la base de données de l'application :
  - table Orthogroup        : une ligne par famille de gènes (OG0000000, ...)
  - table OrthogroupMember  : une ligne par protéine (famille, espèce, accession)
Chaque protéine est reliée à la table Gene quand son accession y existe déjà.

À placer dans le même dossier que orthofinder.py (tardigene/bioinformatics/).

Utilisation (depuis la racine du projet, environnement "tardigene" activé) :
    python tardigene/bioinformatics/ortho_result.py proteomes_orthofinder/OrthoFinder/Results_xxx --reset
Données de test :
    python tardigene/bioinformatics/ortho_result.py Test_data/OrthoFinder/Results_Nov23 --reset

--reset : supprime les orthogroupes déjà en base avant l'import
          (à utiliser quand on relance une analyse complète).
"""

import argparse
import os
import sys

import django

# --- Connexion à Django (pour pouvoir utiliser la base hors de manage.py) ----
# Le script marche qu'il soit à la racine ou dans tardigene/bioinformatics/ :
# on remonte jusqu'au dossier qui contient manage.py (racine du projet).
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = HERE
while not os.path.exists(os.path.join(ROOT, "manage.py")) and os.path.dirname(ROOT) != ROOT:
    ROOT = os.path.dirname(ROOT)
sys.path.insert(0, ROOT)   # pour trouver website/ et tardigene/
sys.path.insert(0, HERE)   # pour trouver orthofinder.py (même dossier que ce script)

# Réglages Django : on reprend automatiquement la valeur écrite dans manage.py
settings_module = "website.settings"
try:
    import re as _re
    with open(os.path.join(ROOT, "manage.py")) as _f:
        _m = _re.search(r"DJANGO_SETTINGS_MODULE['\"]\s*,\s*['\"]([\w.]+)['\"]", _f.read())
    if _m:
        settings_module = _m.group(1)
except OSError:
    pass
os.environ.setdefault("DJANGO_SETTINGS_MODULE", settings_module)
django.setup()

from django.db import transaction  # noqa: E402

from orthofinder import read_orthogroups  # noqa: E402

try:
    from tardigene.models import Record, Gene, Orthogroup, OrthogroupMember  # noqa: E402
except ImportError:
    sys.exit(
        "Les tables Orthogroup et OrthogroupMember n'existent pas encore dans "
        "tardigene/models.py.\nAjoute-les, puis lance :\n"
        "  python manage.py makemigrations\n  python manage.py migrate"
    )


# Noms courts utilisés dans les anciens runs faits à la main (avant orthofinder.py collect)
SHORT_NAMES = {
    "H_exemplaris": "Hypsibius exemplaris",
    "H_henanensis": "Hypsibius henanensis",
    "R_varieornatus": "Ramazzottius varieornatus",
    "P_metropolitanus": "Paramacrobiotus metropolitanus",
}


def species_name(column):
    """'Hypsibius_exemplaris' (nom du fichier .faa) -> 'Hypsibius exemplaris' (nom dans Record)."""
    return SHORT_NAMES.get(column, column.replace("_", " "))


def import_results(results_dir, reset=False):
    # 1. Lecture des résultats OrthoFinder (une ligne par protéine)
    df = read_orthogroups(results_dir)
    print(f"{len(df)} protéines lues dans {df['orthogroup'].nunique()} orthogroupes")

    # 2. Espèces : retrouvées dans Record par leur nom scientifique, créées si absentes.
    #    scientific_name n'est plus une clé unique (clé primaire automatique) :
    #    on prend la première fiche trouvée pour éviter une erreur s'il y a des doublons.
    #    On réutilise get_record() de comparison_pipeline.py (même règle que le reste
    #    de l'appli : "Hypsibius_exemplaris" -> "Hypsibius exemplaris", sans tenir compte
    #    des majuscules), pour ne jamais créer une espèce en double.
    try:
        from tardigene.bioinformatics.comparison_pipeline import get_record
    except ImportError:
        get_record = None

    records = {}
    for column in df["species"].unique():
        name = species_name(column)
        existed = Record.objects.filter(scientific_name__iexact=name).exists()
        if get_record is not None:
            record = get_record(name)
        else:
            record = (Record.objects.filter(scientific_name__iexact=name).order_by("pk").first()
                      or Record.objects.create(scientific_name=name, taxonomy="", references=""))
        if not existed:
            print(f"[attention] espèce absente de Record, ajoutée : {name}")
        records[column] = record

    # 3. Gènes déjà en base, pour faire le lien par accession protéique
    #    (pk = clé primaire automatique de Gene)
    #    protein_accession vaut "" (et non plus None) quand le gène n'a pas de protéine
    genes = dict(
        Gene.objects.exclude(protein_accession__isnull=True)
        .exclude(protein_accession="")
        .values_list("protein_accession", "pk")
    )

    # 4. Écriture dans la base (tout ou rien : en cas d'erreur, rien n'est enregistré)
    with transaction.atomic():
        if reset:
            Orthogroup.objects.all().delete()  # supprime aussi les membres (CASCADE)

        Orthogroup.objects.bulk_create(
            [Orthogroup(id=og) for og in df["orthogroup"].unique()],
            ignore_conflicts=True,
        )
        OrthogroupMember.objects.bulk_create(
            [
                OrthogroupMember(
                    orthogroup_id=row.orthogroup,
                    species=records[row.species],
                    protein_accession=row.gene,
                    gene_id=genes.get(row.gene),
                )
                for row in df.itertuples()
            ],
            batch_size=5000,
            ignore_conflicts=True,
        )

    # 5. Bilan
    linked = int(df["gene"].isin(genes.keys()).sum())
    print(
        f"Import terminé : {Orthogroup.objects.count()} orthogroupes, "
        f"{OrthogroupMember.objects.count()} protéines en base "
        f"({linked} reliées à la table Gene)"
    )


def main():
    parser = argparse.ArgumentParser(description="TardiGene - import des résultats OrthoFinder")
    parser.add_argument("results_dir", help="dossier Results_xxx produit par OrthoFinder")
    parser.add_argument("--reset", action="store_true",
                        help="supprime les orthogroupes déjà en base avant l'import")
    args = parser.parse_args()
    import_results(args.results_dir, args.reset)


if __name__ == "__main__":
    main()