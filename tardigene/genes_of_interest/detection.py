"""
tblastn detection of the genes of interest in the TardiGen genomes.

The reference proteins are searched against each nucleotide BLAST database
(created by `build_blast_db`). tblastn splits a gene into several HSPs (one per
exon, roughly), so the HSPs are first grouped into loci, then filtered.

Thresholds (applied to a locus):
    E-value  <= 1e-5   best HSP of the locus; usual cut-off for a
                       protein-vs-genome homology search between species.
    Coverage >= 30 %   union of the query intervals of the locus. Kept low
                       on purpose: CAHS/SAHS are intrinsically disordered and
                       SEG masks their low-complexity regions, and exons may
                       be missed. It still rejects short isolated matches.
    Identity >= 25 %   length-weighted mean of the HSPs; lower bound of the
                       "twilight zone", used together with the E-value.
"""

import shutil
import subprocess
from pathlib import Path

from tardigene.bioinformatics.analysis import clean_target_id

EVALUE = 1e-5
MIN_COVERAGE = 30.0     # % of the reference protein
MIN_IDENTITY = 25.0     # %
MAX_TARGET_SEQS = 50    # subject sequences (contigs) kept by tblastn
MAX_INTRON = 20000      # max distance (bp) between two HSPs of the same locus
QUERY_OVERLAP = 20      # aa; a larger backward step in the query starts a new copy
TBLASTN_TIMEOUT = 3600  # seconds per genome

TBLASTN_COLUMNS = ["qseqid", "sseqid", "pident", "length", "qstart", "qend",
                   "sstart", "send", "evalue", "bitscore", "qlen"]
INT_COLUMNS = {"length", "qstart", "qend", "sstart", "send", "qlen"}
FLOAT_COLUMNS = {"pident", "evalue", "bitscore"}


def thresholds():
    return {"evalue": EVALUE, "min_coverage": MIN_COVERAGE, "min_identity": MIN_IDENTITY,
            "max_intron": MAX_INTRON}


def reference_accession(qseqid):
    """'sp|P0DOW4|DSUP_RAMVA' -> ('P0DOW4', 'DSUP_RAMVA')."""
    parts = qseqid.split("|")
    if len(parts) >= 3:
        return parts[1], parts[2]
    return qseqid, qseqid


# ---------------------------------------------------------------------------
# tblastn
# ---------------------------------------------------------------------------

def run_tblastn(query_fasta, db_prefix, evalue=EVALUE, threads=2):
    """Run tblastn and return the list of HSPs (dicts keyed by TBLASTN_COLUMNS)."""
    tblastn = shutil.which("tblastn")
    if tblastn is None:
        raise RuntimeError("tblastn est introuvable : installez BLAST+ et ajoutez-le au PATH.")

    command = [
        tblastn,
        "-query", str(query_fasta),
        "-db", str(db_prefix),
        "-evalue", str(evalue),
        "-max_target_seqs", str(MAX_TARGET_SEQS),
        "-num_threads", str(threads),
        "-outfmt", "6 " + " ".join(TBLASTN_COLUMNS),
    ]
    try:
        result = subprocess.run(command, check=True, capture_output=True, text=True,
                                timeout=TBLASTN_TIMEOUT)
    except subprocess.CalledProcessError as error:
        raise RuntimeError(f"Échec de tblastn : {error.stderr.strip()}") from error
    except subprocess.TimeoutExpired as error:
        raise RuntimeError("tblastn a dépassé le temps limite.") from error

    return parse_tblastn(result.stdout)


def parse_tblastn(text):
    hsps = []
    for line in text.splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        values = line.rstrip("\n").split("\t")
        if len(values) != len(TBLASTN_COLUMNS):
            continue
        hsp = {}
        for column, value in zip(TBLASTN_COLUMNS, values):
            if column in INT_COLUMNS:
                hsp[column] = int(value)
            elif column in FLOAT_COLUMNS:
                hsp[column] = float(value)
            else:
                hsp[column] = value
        hsps.append(hsp)
    return hsps


# ---------------------------------------------------------------------------
# Loci
# ---------------------------------------------------------------------------

def _strand(hsp):
    return "+" if hsp["sstart"] <= hsp["send"] else "-"


def _subject_bounds(hsp):
    return min(hsp["sstart"], hsp["send"]), max(hsp["sstart"], hsp["send"])


def _union_length(intervals):
    total = 0
    current_start = current_end = None
    for start, end in sorted(intervals):
        if current_end is None or start > current_end + 1:
            if current_end is not None:
                total += current_end - current_start + 1
            current_start, current_end = start, end
        else:
            current_end = max(current_end, end)
    if current_end is not None:
        total += current_end - current_start + 1
    return total


def group_hsps_into_loci(hsps):
    """
    Group the HSPs of one query on one contig and strand into loci.

    HSPs are walked in the transcription direction; a new locus starts when
    the gap on the genome exceeds MAX_INTRON or when the query goes back
    (a second copy of a tandem-duplicated gene).
    """
    groups = {}
    for hsp in hsps:
        groups.setdefault((hsp["qseqid"], hsp["sseqid"], _strand(hsp)), []).append(hsp)

    loci = []
    for (qseqid, sseqid, strand), members in groups.items():
        members.sort(key=lambda h: _subject_bounds(h)[0], reverse=(strand == "-"))

        current = [members[0]]
        for hsp in members[1:]:
            previous = current[-1]
            if strand == "+":
                gap = _subject_bounds(hsp)[0] - _subject_bounds(previous)[1]
            else:
                gap = _subject_bounds(previous)[0] - _subject_bounds(hsp)[1]
            query_goes_back = hsp["qstart"] < max(h["qend"] for h in current) - QUERY_OVERLAP

            if gap > MAX_INTRON or query_goes_back:
                loci.append(_summarise_locus(qseqid, sseqid, strand, current))
                current = [hsp]
            else:
                current.append(hsp)
        loci.append(_summarise_locus(qseqid, sseqid, strand, current))

    return loci


def _summarise_locus(qseqid, sseqid, strand, hsps):
    qlen = hsps[0]["qlen"]
    aligned = sum(h["length"] for h in hsps)
    starts, ends = zip(*(_subject_bounds(h) for h in hsps))
    accession, entry_name = reference_accession(qseqid)
    contig, contig_url = clean_target_id(sseqid)

    return {
        "reference": accession,
        "reference_name": entry_name,
        "contig": contig,
        "contig_url": contig_url,
        "start": min(starts),
        "end": max(ends),
        "strand": strand,
        "evalue": min(h["evalue"] for h in hsps),
        "bitscore": round(sum(h["bitscore"] for h in hsps), 1),
        "identity": round(sum(h["pident"] * h["length"] for h in hsps) / aligned, 1) if aligned else 0.0,
        "coverage": round(100 * _union_length([(h["qstart"], h["qend"]) for h in hsps]) / qlen, 1)
                    if qlen else 0.0,
        "hsps": len(hsps),
    }


def passes_thresholds(locus, evalue=EVALUE):
    return (locus["evalue"] <= evalue
            and locus["coverage"] >= MIN_COVERAGE
            and locus["identity"] >= MIN_IDENTITY)


def count_distinct_loci(loci):
    """Different references often hit the same genomic locus: count it once."""
    intervals = {}
    for locus in loci:
        intervals.setdefault((locus["contig"], locus["strand"]), []).append((locus["start"], locus["end"]))

    count = 0
    for spans in intervals.values():
        current_end = None
        for start, end in sorted(spans):
            if current_end is None or start > current_end:
                count += 1
                current_end = end
            else:
                current_end = max(current_end, end)
    return count


def summarise_gene(loci, evalue=EVALUE):
    """
    Detection result of one gene in one genome, from the loci of all its
    reference proteins: the best locus (lowest E-value, then highest
    bitscore) and the number of distinct loci passing the thresholds.
    """
    kept = [locus for locus in loci if passes_thresholds(locus, evalue)]
    if not kept:
        return {"status": "not_found"}

    best = min(kept, key=lambda locus: (locus["evalue"], -locus["bitscore"]))
    return {"status": "found", "best_hit": best, "loci": count_distinct_loci(kept)}


def detect_in_genome(query_fasta, db_prefix, genes, evalue=EVALUE, threads=2):
    """
    Search every reference protein against one genome.
    genes: catalogue entries. Returns {gene slug: result}.
    """
    owner = {accession: gene.slug for gene in genes for accession in gene.uniprot_accessions}
    loci_by_gene = {gene.slug: [] for gene in genes}

    for locus in group_hsps_into_loci(run_tblastn(Path(query_fasta), db_prefix, evalue, threads)):
        slug = owner.get(locus["reference"])
        if slug:
            loci_by_gene[slug].append(locus)

    results = {}
    for gene in genes:
        if not gene.has_reference:
            results[gene.slug] = {"status": "no_reference"}
        else:
            results[gene.slug] = summarise_gene(loci_by_gene[gene.slug], evalue)
    return results
