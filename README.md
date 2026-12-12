# TardiGen
 
TardiGen is a web application to explore the genomes of tardigrades, the microscopic animals known for surviving radiation, desiccation and extreme temperatures.
 
Biologists can:
 
- browse the **species** catalogue (taxonomy, assemblies, assembly statistics);
- search **genes**, including the stress-tolerance genes of interest (Dsup, CAHS, SAHS) detected in each genome;
- **compare** the assemblies of several species (genome size, N50, GC, protein-coding genes, gene density, BUSCO) with charts and a CSV export, and add a species from NCBI, Ensembl Metazoa or NGDC-CNCB directly from the Comparison page;
- **analyse sequences**: BLASTn against the tardigrade genomes, multiple alignment with MAFFT;
- explore **gene families** (orthogroups) computed with OrthoFinder;
- propose new data through the **import** form (files are checked, stored, then reviewed by a moderator); the taxonomy (GBIF), the description (Wikipedia, otherwise GBIF) and the publication linked to the NCBI assembly (PubMed) of a new species are filled in automatically;
- create an **account**, validated by a moderator.
 
Built with Django 4.2 and SQLite. The interface is in French.
 
---
 
## Contents
 
1. [Requirements](#1-requirements)
2. [Installation](#2-installation)
3. [Adding data](#3-adding-data)
4. [OrthoFinder (optional)](#4-orthofinder-optional)
5. [User accounts](#5-user-accounts)
6. [Command summary](#6-command-summary)
7. [Troubleshooting](#7-troubleshooting)
8. [Project structure](#8-project-structure)
9. [Authors](#9-authors)
10. [Data sources and licences](#10-data-sources-and-licences)
 
---
 
## 1. Requirements
 
- **Linux** (on Windows, use WSL with Ubuntu)
- **Python 3.8**
- **BLAST+**: BLASTn searches, BLAST databases, detection of the genes of interest (`tblastn`)
- **MAFFT**: multiple sequence alignment
- **OrthoFinder** (optional): gene families, see [section 4](#4-orthofinder-optional)
- **BUSCO** (optional): completeness score of the assemblies, see [section 3](#busco-score-optional)
- An **Internet connection** to download genomes from NCBI
 
---
 
## 2. Installation
 
### 2.1 System tools
 
```bash
sudo apt update
sudo apt install git build-essential libsqlite3-dev ncbi-blast+ mafft
```
 
Check that the tools are found:
 
```bash
blastn -version
mafft --version
```
 
### 2.2 Get the code
 
```bash
git clone https://github.com/aimyca/TardiGene.git
cd TardiGene
```
 
### 2.3 Python 3.8
 
If `python3.8 --version` already works, go to 2.4. Otherwise, install it with [pyenv](https://github.com/pyenv/pyenv):
 
```bash
pyenv install 3.8.13
pyenv local 3.8.13
```
 
### 2.4 Virtual environment and packages
 
```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```
 
Run `source .venv/bin/activate` again every time you open a new terminal.
 
### 2.5 Database and administrator account
 
```bash
python manage.py migrate
python manage.py createsuperuser
```
 
For **Username**, type your **e-mail address**: the login page asks for an e-mail.
 
### 2.6 Start the site
 
```bash
python manage.py runserver
```
 
Open **http://127.0.0.1:8000/** and log in with the account created in 2.5. Stop the server with `Ctrl+C`.
 
---
 
## 3. Adding data
 
A fresh installation has no species. The command below downloads the NCBI genome, builds its BLAST database and searches the genes of interest in it.
 
```bash
# Add a species from its NCBI accession
python manage.py update_species_data --add NCBI GCA_001949185.1 --name "Ramazzottius varieornatus"
 
# Update every species already in the database (after a git pull, for example):
# genome, BLAST database, genes of interest and DNA of the annotated genes
python manage.py update_species_data
```
 
- `--dry-run` shows what would be done and the size of the genomes, without downloading anything.
- Above 200 MB, a confirmation is asked (`--yes` to accept, `--max-size` to change the limit).
- Steps already done are skipped; `--force` redoes everything.
- Genomes (`data/`) and BLAST databases are not tracked by git: each member runs the command on their own computer.
 
The genes of interest and their UniProt reference proteins are listed in `tardigene/genes_of_interest/catalog.py`. After changing this list, run `python manage.py fetch_genes_of_interest` and commit the 2 files it updates.

### From the website: the Import page

Every addition goes through the **Importer** page (you must be logged in):

1. choose an existing species, or describe a new one;
2. its public assemblies are then searched automatically in NCBI and Ensembl Metazoa; choose one, or type its number (NCBI `GCA_…`/`GCF_…`, or NGDC `GWH…`: NGDC can only be searched by number). Its statistics (size, N50, GC, genes, BUSCO) are read from that database, and the file becomes optional;
3. optionally add your own file (genome, proteins, annotations or gene table). The values the public database does not give are computed from it: size, number of sequences, N50 and %GC from a genome, protein-coding genes from a GFF3/GTF file, number of proteins from a protein FASTA. Without a public assembly, they go to an assembly named `import_<species>`. A gene table (CSV, only the `gene_id` column is required) adds its genes to the gene list without removing the others.

**Moderators'** imports are added at once. **Other contributors'** imports wait as *pending*: moderators review them on `/compte/moderation/contributions/` (link on the Moderation page) and validate or refuse them. The **Historique** page lists the imports and their status (moderators see every import, contributors their own).

Once an import is added, the genome of the species is **prepared for BLAST in the background**: the uploaded genome, or the NCBI genome (downloaded), becomes a BLAST database, the genes of interest are searched in it and, when NCBI has an annotation for the assembly, its genes are imported into the gene list (an uploaded GFF3/GTF file is imported the same way). The species page shows the progress (*Génome et BLAST*), and moderators can launch it again if it failed. Assemblies that are only on NGDC-CNCB cannot be downloaded automatically: only their statistics are shown. The same preparation from the terminal:

```bash
python manage.py prepare_species --species "Ramazzottius varieornatus" --accession GCA_001949185.1
python manage.py prepare_species --species "Hypsibius sp." --genome path/to/genome.fna
# Only the gene list, for a species already ready for BLAST
python manage.py prepare_species --species "Ramazzottius varieornatus" --accession GCA_001949185.1 --genes-only
# Only the DNA of the genes (NCBI CDS file)
python manage.py prepare_species --species "Ramazzottius varieornatus" --accession GCA_001949185.1 --cds-only
```

Every import is saved as a JSON file in `data/imports/contributions/`, its file in `data/imports/files/`, and the preparation progress in `data/imports/preparation/` (not tracked by git).

### BUSCO score (optional)

The BUSCO completeness score takes from minutes to hours per genome, so it is never computed during an import: run it in the background (for example every night with cron). BUSCO is installed in its own conda environment:

```bash
conda create -n busco -c conda-forge -c bioconda --strict-channel-priority busco
python manage.py compute_busco --dry-run   # assemblies without a score, and the genome used
python manage.py compute_busco --cpu 8     # computes the missing scores (lineage metazoa_odb10)
```

Only genomes already downloaded in `data/` are used. The score is stored as a whole number (92.6 % is shown as 93).

Statistics from the terminal:

```bash
python manage.py add_species NCBI GCA_002082055.1      # adds the species, statistics read on NCBI (saved)
python manage.py compute_statistics --genome genome.fna --annotation genes.gff3 --proteins proteins.faa   # nothing is saved
```

`python manage.py update_species_data` still prepares every species of the database at once.

---
 
## 4. OrthoFinder (optional)
 
The "Orthogroups" section of the Comparison page needs OrthoFinder results. The analysis is run once, outside the website.
 
1. Install [OrthoFinder](https://github.com/davidemms/OrthoFinder) (>= 2.5.5), for example with conda:
 
```bash
conda install -c bioconda orthofinder
```
 
2. Collect the proteomes of the species in `data/` and run OrthoFinder:
 
```bash
python tardigene/bioinformatics/orthofinder.py all --out proteomes_orthofinder
```
 
3. Import the results into the database (`--reset` replaces the previous results):
 
```bash
python tardigene/bioinformatics/ortho_result.py proteomes_orthofinder/OrthoFinder/Results_xxx --reset
```
 
   Replace `Results_xxx` with the folder created by OrthoFinder.
 
The results of the 4 tardigrades (*H. exemplaris*, *H. henanensis*, *P. metropolitanus*, *R. varieornatus*) are in `Test_data/OrthoFinder/result_orthofinder_tardigrade`. They are not stored in git with the database: each member imports them once into their own database:
 
```bash
python tardigene/bioinformatics/ortho_result.py Test_data/OrthoFinder/result_orthofinder_tardigrade --reset
```
 
Run it again after deleting one of these species. Test data are also provided in `Test_data/OrthoFinder/Results_Nov23`. They are bacteria (*Mycoplasma*), not tardigrades: the import adds them as species, so only use them on a copy of the database.
 
---
 
## 5. User accounts
 
| Role | Import data | Validate / delete accounts | Admin (`/admin/`) |
|---|---|---|---|
| Contributor | yes | no | no |
| Moderator | yes | yes | no |
| Superuser | yes | yes | yes |
 
- Anyone can request an account. It stays **inactive** until a moderator validates it on `/compte/moderation/`.
- Superusers can edit or delete species, assemblies and genes on `/admin/`.
 
### E-mails (forgotten password)
 
In development, e-mails are not sent: they are printed in the terminal running `runserver` (copy the reset link from there).
 
In production, replace the e-mail lines of `website/settings.py` with a real SMTP server:
 
```python
import os
 
EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST = "smtp.gmail.com"
EMAIL_PORT = 587
EMAIL_USE_TLS = True
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD")
DEFAULT_FROM_EMAIL = "TardiGen <tardigen.contact@gmail.com>"
```
 
Define `EMAIL_HOST_USER` and `EMAIL_HOST_PASSWORD` as environment variables on the server. Never write the password in the code.
 
---
 
## 6. Command summary
 
| Command | Purpose |
|---|---|
| `python manage.py runserver` | Start the site |
| `python manage.py update_species_data --add NCBI <accession> --name "<species>"` | Add a species |
| `python manage.py update_species_data` | Update every species (genome, BLAST database, genes of interest) |
| `python manage.py build_blast_db` | Rebuild the BLAST databases only |
| `python manage.py detect_genes_of_interest` | Search the genes of interest only |
| `python manage.py compute_statistics --genome <file>` | Statistics from NCBI and/or from files (nothing saved) |
| `python manage.py prepare_species --species "<species>" --accession <GCA_…>` | Genome, BLAST database and genes of interest of one species |
| `python manage.py compute_busco` | BUSCO score of the assemblies that have none (`--dry-run` to list them) |
| `python manage.py fetch_genes_of_interest` | Download the UniProt reference proteins of the genes of interest |
| `python manage.py createsuperuser` | Create an administrator |
| `python manage.py create_moderator <email> --first-name <First> --last-name <Last>` | Create or promote a moderator |
| `python manage.py remove_moderator <email>` | Remove the moderator role (`--delete` deletes the account) |
| `python manage.py changepassword <email>` | Reset a password |
| `python manage.py add_species <NCBI\|NGDC\|ENSEMBL> <identifier>` | Add or update an assembly for the comparison (statistics only) |
| `python manage.py test tardigene` | Run the tests of the application |
 
---
 
## 7. Troubleshooting
 
| Problem | Solution |
|---|---|
| `pip install` fails on `pysqlite3` | `sudo apt install build-essential libsqlite3-dev`, then run `pip install -r requirements.txt` again |
| "BLAST+ (blastn, blastdbcmd) est introuvable" | `sudo apt install ncbi-blast+` |
| "MAFFT est introuvable" | `sudo apt install mafft` |
| "Aucune base BLAST disponible pour le moment" | Add a species ([section 3](#3-adding-data)) or run `python manage.py build_blast_db` |
| `CommandError: Aucune espèce à traiter` | The database has no species yet: use `--add` ([section 3](#3-adding-data)) |
| `Error: That port is already in use` | Another server is running: stop it, or use `python manage.py runserver 8001` |
| Cannot log in as superuser | The username must be your e-mail address (see 2.5) |
| Orthogroups section is empty | Import OrthoFinder results ([section 4](#4-orthofinder-optional)) |
| A page still shows the old version | Reload without cache: `Ctrl+F5` |
| "Ajouter une espèce" opens the login page | Adding a species requires an account: log in first |
| "Impossible de lire les statistiques de …" | No internet connection, or the accession does not exist in that database |
| An Ensembl species has no GC or gene count | Ensembl does not provide them: add the same assembly from NCBI, values are merged |
 
---
 
## 8. Project structure
 
```
TardiGene/
├── manage.py
├── requirements.txt
├── website/                  Django settings and main URLs
├── tardigene/                The application
│   ├── views.py, urls.py, models.py
│   ├── accounts_views.py     Signup, login, moderation
│   ├── import_forms.py       Checks of the import form
│   ├── contributions.py      Imports, moderation of contributions
│   ├── gene_import.py        Genes from GFF3/GTF files and CSV gene tables
│   ├── species_preparation.py  Background preparation of a genome (BLAST, genes)
│   ├── templatetags/         Template filters (numbers, references, taxonomy)
│   ├── bioinformatics/       BLAST, MAFFT, statistics, OrthoFinder
│   ├── genes_of_interest/    Catalogue, reference proteins, detection
│   ├── web/                  NCBI, Ensembl, NGDC-CNCB, GBIF, Wikipedia, PubMed
│   ├── management/commands/  Command-line tools (section 6)
│   └── static/tardigene/     CSS, JavaScript, example files
├── templates/                HTML pages
├── Test_data/                Test data (BLAST, OrthoFinder)
└── data/                     Genomes, BLAST databases, imports, BUSCO (not tracked by git)
```
 
---

## 9. Authors

Group project, Master 2 Bioinformatics, Université de Bordeaux, 2026.

- Anna Borderie
- Aimy Carrey
- Fatima Rahmani
- Mairam Gaye
- Mona Ouazzani 
- Rosa Mahmoud
- Roukhaya Gueye

---

## 10. Data sources and licences

| Source | Used for | Licence / terms |
|---|---|---|
| NCBI (GenBank, RefSeq, Datasets, E-utilities, PubMed) | Assemblies, statistics, genomes, annotations, linked publications | Public data, [NCBI policies](https://www.ncbi.nlm.nih.gov/home/about/policies/) |
| Ensembl Metazoa | Assemblies and statistics | [Ensembl terms of use](https://www.ensembl.org/info/about/legal/) |
| NGDC-CNCB (Genome Warehouse) | Assemblies and statistics | NGDC terms of use |
| GBIF | Taxonomy, and the description of species without a Wikipedia page | CC BY 4.0 (GBIF Backbone Taxonomy), cite GBIF.org |
| Wikipedia | Species descriptions (page summary) | CC BY-SA 4.0: the source link is shown with every description |
| UniProt | Reference proteins of the genes of interest | CC BY 4.0 |
| Plotly.js | Charts of the Comparison page | MIT (local copy in `tardigene/static/tardigene/js/vendor/`) |

Tools to cite: BLAST+ (Camacho et al., 2009), MAFFT (Katoh & Standley, 2013), OrthoFinder (Emms & Kelly, 2019), BUSCO (Manni et al., 2021).

Contact: tardigen.contact@gmail.com
