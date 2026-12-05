"""
Configuration file for web utilities
"""

NCBI_API = "https://api.ncbi.nlm.nih.gov/datasets/v2"
NCBI_FTP = "https://ftp.ncbi.nlm.nih.gov"
NGDC_API = "https://ngdc.cncb.ac.cn/gwh/api/public"
ENSEMBL_API = "https://rest.ensembl.org"
ENSEMBL_FTP = "https://ftp.ensemblgenomes.ebi.ac.uk/pub/metazoa/current"

HEADERS = {
    "Accept": "application/json",
    "User-Agent": "TardiGene/1.0"
}

TIMEOUT = (30, 180)
FTP_TIMEOUT = 60

FILE_TYPES = ("fna", "gff", "faa")

MAX_FAILURES_WITHOUT_PROGRESS = 3
PAUSE_BETWEEN_ATTEMPTS = 5
