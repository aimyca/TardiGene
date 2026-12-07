"""
Catalogue of tardigrade genes of interest (stress tolerance, DNA protection).

Each entry lists the UniProt accessions of its reference proteins. They were
checked on the UniProt REST API (all reviewed Swiss-Prot entries):

    Dsup  P0DOW4 (DSUP_RAMVA)
    CAHS  R. varieornatus CAHS1-3 + H. exemplaris CAHS 77580, 77611, 86272,
          89226, 94063, 94205
    SAHS  R. varieornatus SAHS1-2

DODA1 and TRID1 (Hypsibius henanensis) have no entry in UniProtKB (nor in NCBI
Protein, which only holds COI fragments for this species), and the
"heat-soluble proteins" of Echiniscus testudo are a group with no UniProt
entry. Those genes are displayed without detection (empty accession list).

No role text is written here: the role displayed on the site is the UniProt
"Function" annotation of the reference proteins. The reference sequences and
their UniProt functions are downloaded by
    python manage.py fetch_genes_of_interest
and homologues are searched in the TardiGen genomes by
    python manage.py detect_genes_of_interest
"""

import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Tuple
from urllib.parse import quote_plus

PACKAGE_DIR = Path(__file__).resolve().parent

# Reference proteins (FASTA tracked by git, written by fetch_genes_of_interest)
REFERENCE_FASTA = PACKAGE_DIR / "reference_proteins.fasta"

# UniProt "Function" text of each gene (JSON tracked by git, written by fetch_genes_of_interest)
REFERENCE_FUNCTIONS = PACKAGE_DIR / "reference_functions.json"

# Stress categories, in display order (one filter tab each on the gene list page)
STRESS_CATEGORIES = ("Radiations", "Dessiccation", "Stress oxydatif", "Chaleur")

PUBMED_SEARCH_URL = "https://pubmed.ncbi.nlm.nih.gov/?term="
UNIPROT_ENTRY_URL = "https://www.uniprot.org/uniprotkb/{}/entry"


def uniprot_entry_url(accession):
    return UNIPROT_ENTRY_URL.format(accession)


@dataclass(frozen=True)
class GeneOfInterest:
    slug: str                       # stable key used in the detection JSON
    name: str                       # displayed name
    kind: str                       # "Protéine", "Famille de protéines", ...
    category: str                   # one of STRESS_CATEGORIES
    documented_species: Tuple[str, ...]
    pubmed_query: str
    uniprot_accessions: Tuple[str, ...] = field(default_factory=tuple)

    @property
    def pubmed_url(self):
        return PUBMED_SEARCH_URL + quote_plus(self.pubmed_query)

    @property
    def category_slug(self):
        """'Stress oxydatif' -> 'stress-oxydatif' (used by the filter tabs)."""
        return category_slug(self.category)

    @property
    def has_reference(self):
        """False when no reference protein exists: the gene cannot be detected."""
        return bool(self.uniprot_accessions)


GENES_OF_INTEREST = (
    GeneOfInterest(
        slug="dsup",
        name="Dsup",
        kind="Protéine",
        category="Radiations",
        documented_species=("Ramazzottius varieornatus",),
        pubmed_query="Dsup AND tardigrade",
        uniprot_accessions=("P0DOW4",),
    ),
    GeneOfInterest(
        slug="cahs",
        name="CAHS",
        kind="Famille de protéines",
        category="Dessiccation",
        documented_species=("Ramazzottius varieornatus", "Hypsibius exemplaris"),
        pubmed_query="CAHS AND tardigrade",
        uniprot_accessions=(
            # Ramazzottius varieornatus: CAHS1, CAHS2, CAHS3
            "J7M799", "J7MDG6", "J7M3T1",
            # Hypsibius exemplaris: CAHS 94205, 86272, 77580, 77611, 89226, 94063
            "P0CU45", "P0CU46", "P0CU43", "P0CU44", "P0CU47", "P0CU50",
        ),
    ),
    GeneOfInterest(
        slug="sahs",
        name="SAHS",
        kind="Famille de protéines",
        category="Dessiccation",
        documented_species=("Ramazzottius varieornatus",),
        pubmed_query="SAHS AND tardigrade",
        # Ramazzottius varieornatus: SAHS1, SAHS2
        uniprot_accessions=("J7MFT5", "J7MAN2"),
    ),
    GeneOfInterest(
        slug="doda1",
        name="DODA1",
        kind="Gène",
        category="Stress oxydatif",
        documented_species=("Hypsibius henanensis",),
        pubmed_query="DODA1 AND tardigrade",
        # No UniProt entry for H. henanensis: displayed without detection
    ),
    GeneOfInterest(
        slug="trid1",
        name="TRID1",
        kind="Protéine",
        category="Radiations",
        documented_species=("Hypsibius henanensis",),
        pubmed_query="TRID1 AND tardigrade",
        # No UniProt entry for H. henanensis: displayed without detection
    ),
    GeneOfInterest(
        slug="heat_soluble",
        name="Protéines thermosolubles",
        kind="Groupe de protéines",
        category="Chaleur",
        documented_species=("Echiniscus testudo",),
        pubmed_query='"heat soluble" AND "Echiniscus testudo"',
        # A group of proteins, not a single reference: displayed without detection
    ),
)


def get_gene(slug):
    for gene in GENES_OF_INTEREST:
        if gene.slug == slug:
            return gene
    return None


def all_reference_accessions():
    """Every reference accession of the catalogue, in catalogue order."""
    return [accession for gene in GENES_OF_INTEREST for accession in gene.uniprot_accessions]


def accession_to_gene():
    """{UniProt accession: gene slug}."""
    return {accession: gene.slug
            for gene in GENES_OF_INTEREST for accession in gene.uniprot_accessions}


def normalize(text):
    """Lower case, no accents, single spaces: 'Protéines  THERMO' -> 'proteines thermo'."""
    decomposed = unicodedata.normalize("NFKD", text or "")
    without_accents = "".join(char for char in decomposed if not unicodedata.combining(char))
    return " ".join(without_accents.casefold().split())


def category_slug(category):
    return normalize(category).replace(" ", "-")


def gene_matches(gene, query):
    """
    True if the query is found in the name, the type, the stress category or a
    documented species (case and accents ignored).
    """
    needle = normalize(query)
    if not needle:
        return False
    fields = (gene.name, gene.kind, gene.category) + tuple(gene.documented_species)
    return any(needle in normalize(value) for value in fields)


def search_genes(query):
    """Genes of the catalogue matching a search, in catalogue order."""
    return [gene for gene in GENES_OF_INTEREST if gene_matches(gene, query)]
