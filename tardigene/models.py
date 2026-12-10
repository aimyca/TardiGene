"""
This file contains the relationnal schemas for the database
Since Tardigrada genomes can weigh up to a couple Gigs, it would be wiser to only store accession ids 

ids may not be shared due to different source online databases, better use the scientific name 

In order to display gene names, two solutions :
    1) Use the annotation file (if supplied), and allow user to extract the name, & the sequence (from positions) in the genome 
    2) Use the sequences from a different database (more prone to breaking with api updates)

If the genome is provided by the user, they can either :
    1) Input their own annotation file 
    2) Perform alignement (using a dispatch with BLAST, or locally using BLAT, MAFFT etc against the database, in which case the database should not be empty -> raise DataBaseEmpty exception)


GFF parsing : https://biopython.org/wiki/GFF_Parsing
GTF/GFF parsing : package pyranges 

--- 
WARNING : models.ForeignKey(unique=True) is better handled with models.OneToOneField()
"""
from django.db import models
from django.db.models import F, Q # Constraints 

class Record(models.Model):
    """
    Base storage class allowing retrieval in frontend 
    Should NOT be used when user uploads individual genes/transcripts/proteins.
    """
    # Autoprimary key avoids duplicates
    scientific_name = models.CharField(max_length=255)
    name = models.CharField(max_length=255, blank=True) # some species don't have vernacular names
    description = models.TextField(blank=True) # brief description of the organism
    taxonomy = models.CharField(max_length=2048)
    references = models.TextField()

    def __str__(self):
        return f"{self.scientific_name} ({self.taxonomy})"

class SequenceRessource(models.Model):
    """
    Abstract class shared by Genome and Transcriptome
    """
    record = models.OneToOneField(Record, on_delete=models.CASCADE,
                                  primary_key=True, related_name="%(class)s")
    name = models.CharField(max_length=255)
    description = models.TextField() # description of the genome (assembly, raw reads etc)
    sequence = models.BinaryField(default=b'') # stores gziped genome 
    accession = models.CharField(max_length=255, blank=True)
    annotations = models.TextField(null=True, blank=True)

    class Meta:
        abstract = True

    def __str__(self):
        return self.name

class Genome(models.Model):
    """
    Stores genomes from various databases
    """
    is_assembled = models.BooleanField(null=True) # default field value is None


class Transcriptome(models.Model):

    def __str__(self):
        return f"{self.name}"

class Assembly(models.Model):
    """
    It is assumed there may be multiple assemblies for a given species therefore the primary key cannot be species name. 
    No delete cascade should be applied as this relation will be used for the history.
    """
    SOURCES = [
        ("NCBI", "NCBI"),
        ("ENSEMBL", "Ensembl Metazoa"),
        ("NGDC", "NGDC-CNCB"),
    ]

    id = models.CharField(max_length=511, primary_key=True)
    species = models.ForeignKey(Record, on_delete=models.PROTECT, related_name="assemblies")
    classe = models.CharField(max_length=255, blank=True, default="")
    genes = models.IntegerField(null=True, blank=True)
    proteins = models.IntegerField(blank=True, null=True)
    gc = models.FloatField(blank=True, null=True)
    n50 = models.BigIntegerField(blank=True, null=True)
    busco = models.IntegerField(blank=True, null=True)
    # Fields used for genome comparison 
    genome_size = models.BigIntegerField(blank=True, null=True)
    n_sequences = models.IntegerField(null=True, blank=True)
    gene_density = models.FloatField(blank=True, null=True)
    assembly_level = models.CharField(max_length=50, blank=True, default="")

    # Source database 
    source = models.CharField(max_length=10, choices=SOURCES, blank=True, default="")
    source_identifier = models.CharField(max_length=255, blank=True, default="")

    def __str__(self):
        return f"{self.species.scientific_name} ({self.id})"

class Gene(models.Model):
    """
    Table allowing for the storage of genes and genomic regions. Used for ortholog analysis...
    on_delete = PROTECT : since genes can be imported independantly from genomes / transcriptomes.
    """
    class Strand(models.TextChoices): # Enum 
        PLUS = "+", "Forward"
        MINUS = "_", "Reverse"
        UNKNOWN = ".", "Unknown"


    gene_id = models.CharField(unique=True, max_length=4095)
    genome = models.ForeignKey(Genome, on_delete=models.PROTECT, blank=True, null=True)
    transcriptome_id = models.ForeignKey(Transcriptome, models.PROTECT, blank=True, null=True)
    gene_name = models.CharField(max_length=2047)
    # seq_id = models.CharField(max_length=511)
    seq = models.TextField(null=True)
    start = models.BigIntegerField(blank=True, null=True)
    end = models.BigIntegerField(blank=True, null=True)
    strand = models.CharField(max_length=1, choices=Strand.choices, blank=True)
    protein_accession = models.CharField(max_length=63, blank=True) # if the gene is protein coding
    # Assembly whose annotation the gene comes from (empty for genes imported on their own)
    assembly = models.ForeignKey(Assembly, on_delete=models.CASCADE, null=True, blank=True,
                                 related_name="annotated_genes")

    # Databases whose identifier follows the prefix in an NCBI FASTA header 
    HEADER_DATABASES = ("gb", "emb", "dbj", "ref", "sp", "tr", "pir", "prf")

    @property
    def accession(self):
        """
        Human-readable gene identifier.
          'gi|290752267|emb|CBH40238.1|' -> 'CBH40238.1'
          'HYPEX_000123'                 -> 'HYPEX_000123'
        """
        parts = [part for part in (self.gene_id or "").split("|") if part]
        for index, part in enumerate(parts[:-1]):
            if part in self.HEADER_DATABASES:
                return parts[index + 1]
        return parts[-1] if parts else self.gene_id

    @property
    def display_name(self):
        """Actual gene name, or None if the name is just the raw FASTA header."""
        name = (self.gene_name or "").strip()
        if not name or name == self.gene_id or "|" in name:
            return None
        return name

    @property
    def display_protein_accession(self):
        """Stored protein accession, otherwise the one parsed from the FASTA header."""
        if self.protein_accession:
            return self.protein_accession
        if "|" in (self.gene_id or "") and self.accession != self.gene_id:
            return self.accession
        return None

    @property
    def sequence_length(self):
        """Length of the stored sequence, or None if there is no sequence."""
        sequence = (self.seq or "").strip()
        return len(sequence) if sequence and sequence != "NA" else None

    @property
    def sequence_type(self):
        """
        'nucleotide' or 'protein', guessed from the sequence letters.
        A sequence made of at least 90 % A/C/G/T/U/N is considered nucleotidic
        """
        sequence = (self.seq or "").strip().upper()
        if not sequence or sequence == "NA":
            return None
        nucleotides = sum(sequence.count(base) for base in "ACGTUN")
        return "nucleotide" if nucleotides / len(sequence) >= 0.9 else "protein"

    @property
    def length_unit(self):
        """'pb' (base pairs) for DNA/RNA, 'aa' (amino acids) for proteins."""
        return {"nucleotide": "pb", "protein": "aa"}.get(self.sequence_type, "")


    class Meta:
        """Makes sure start <= end"""
        constraints = [
            models.CheckConstraint(
                check=Q(start__isnull=True) | Q(end__isnull=True) | Q(start__lte=F("end")),
                name="gene_start_lte_end",
            ),
        ]
class Orthogroup(models.Model):
    """
    Famille de gènes (orthogroupe) calculée par OrthoFinder.
    Une ligne par famille, ex. OG0000000.
    """
    id = models.CharField(primary_key=True, max_length=31)

    def __str__(self):
        return self.id


class OrthogroupMember(models.Model):
    """
    Une protéine d'une espèce dans une famille de gènes.
    gene reste vide si la protéine n'existe pas (encore) dans la table Gene.
    """
    orthogroup = models.ForeignKey(Orthogroup, on_delete=models.CASCADE, related_name="members")
    species = models.ForeignKey(Record, on_delete=models.CASCADE, related_name="orthogroup_members")
    protein_accession = models.CharField(max_length=63)
    gene = models.ForeignKey(Gene, on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        unique_together = ("orthogroup", "protein_accession")

    def __str__(self):
        return f"{self.protein_accession} ({self.orthogroup_id})"