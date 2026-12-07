# TardiGene

## Synopsis

Tardigene is a self-hosted web app allowing biologists to navigate through genomic data of various species of Tardigrada. It lets users perform multiple sequence alignment (MSA) using BLASTn, MAFFT & KMA (for gziped genomes) on assembled genomes. From that point, it is possible to access percentage identity, orthology profiles (using OrthoFinder) and phylogeny (tree ploting using Biobython's Phylo module). Raw reads alignment on a reference genome, or _de novo_ assembly may be implemented later.

## Installation 

You can install Tardigene by cloning the repo : 

```bash
git clone git@github.com:aimyca/TardiGene.git
```

It is advised to use Python version 3.8.13. You may install multiple python versions alongside your system install using `pyenv` (see the `pyenv` [repo](https://github.com/pyenv/pyenv) for installation details). Once installed, run the following command : 

```bash
pyenv install 3.8.13

# Then, in the Tardigene directory, set a local python version to 3.8.13
pyenv local 3.8.13 
# You can check which version you're using with :
pyenv version
```

You will need a virtual environment in order to run the application, you can create one using python :

```bash 
python -m venv .venv 
source .venv/bin/activate
```

And then install the python packages using the requirements.txt file :

```bash
pyenv pip install -r requirements.txt
```

### BLAST databases

The BLAST databases (`data/blast_db/`) are not tracked by git. Each member must regenerate them after every `git pull` :

```bash
python manage.py build_blast_db
```

## Dependancies

Tardigene requires 3 external tools to run alignments :

- MAFFT (>=7.307)

```bash
sudo apt install mafft 
```

- KMA (>=1.3) which you need to compile from source from : https://bitbucket.org/genomicepidemiology/kma/src/master/

(need to configure MAFFT executable location)

- Orthofinder (>=2.5.5), which needs to be installed from [this repo](https://github.com/davidemms/orthofinder#installing-orthofinder-on-linux).

You will need to add the binaries on your system's PATH by adding them into your bashrc :

```bash
# Inside ~/.bashrc
PATH=$PATH:path/to/binary

# For example with OrthoFinder 
PATH=$PATH:OrthoFinder_source/orthofinder.py
```

Note : need to include instructions regarding `pyproject.toml`.





## E-mail configuration (forgotten password)

Users who forget their password can request a reset link by e-mail from the login page

### Development

By default, e-mails are **not really sent**: they are printed in the terminal running
`python manage.py runserver`. Copy the link from the terminal to test the reset.

```python
# website/settings.py
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
DEFAULT_FROM_EMAIL = "TardiGen <no-reply@tardigen.fr>"
```

### Production

Once the platform is deployed, replace these 2 lines in `website/settings.py` with a real SMTP server:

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

Then define the login and password as environment variables on the server.
**Never write the password in the code and never push it to GitHub.**

```bash
export EMAIL_HOST_USER="tardigen.contact@gmail.com"
export EMAIL_HOST_PASSWORD="the-app-password"
```

## User accounts and moderation

New accounts are inactive until a moderator validates them on `/compte/moderation/`.
To create (or promote) a moderator account:

```bash
python manage.py create_moderator email@example.com --first-name First --last-name Last
```



## User accounts

### Roles

| Role | Import data | Validate / delete accounts | Django admin (`/admin/`) |
|---|---|---|---|
| Contributor | yes | no | no |
| Moderator | yes | yes | no |
| Superuser (administrator) | yes | yes | yes |

- Anyone can request an account on `/compte/inscription/`. New accounts are **inactive** until a moderator validates them.
- There can be as many moderators as needed. They all share the same rights.
- A superuser has every right automatically, even without being in the "Modérateurs" group.

### Moderation page

Moderators manage accounts on `/compte/moderation/`:

- **Pending requests**: validate or reject (a rejected request is deleted).
- **Active accounts**: make someone a moderator, remove the moderator role, or delete the
  account (for example when someone leaves the lab).
- A moderator cannot modify or delete his own account, and administrator (superuser) accounts
  cannot be modified from this page.
- Deleting an account does not delete any genomic data.

### Command line

```bash
# Create a moderator (or promote an existing account)
python manage.py create_moderator email@example.com --first-name First --last-name Last

# Remove the moderator role (the account stays active as a contributor)
python manage.py remove_moderator email@example.com

# Delete an account completely
python manage.py remove_moderator email@example.com --delete

# Create a superuser (full rights, access to /admin/)
python manage.py createsuperuser

# Reset a password manually
python manage.py changepassword email@example.com
```

### Passwords

While typing, the signup and new password pages show a strength bar (weak / medium / strong)
and explain which rule is not respected. The rules are Django's default validators:

- at least 8 characters;
- not only digits;
- different from the user's name and e-mail address;
- not a common password (list of 20,000 common passwords).

A password is shown as **strong** with 12 characters or more and at least 3 kinds of characters
(lowercase, uppercase, digits, symbols).

### Forgotten password

Users can reset their password from the login page ("Mot de passe oublié ?"). They receive a
**single-use link** by e-mail and choose a new password themselves (pending accounts receive
nothing until they are validated).

#### Development

E-mails are **not really sent**: they are printed in the terminal running
`python manage.py runserver`. Copy the link from the terminal to test the reset.

```python
# website/settings.py
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
DEFAULT_FROM_EMAIL = "TardiGen <no-reply@tardigen.fr>"
```

#### Production

Once the platform is deployed, replace these 2 lines in `website/settings.py` with a real
SMTP server (university mail server, a dedicated Gmail account with an app password,
Brevo, Mailjet...):

```python
import os

EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST = "smtp.gmail.com"        # or the university SMTP server
EMAIL_PORT = 587
EMAIL_USE_TLS = True
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD")
DEFAULT_FROM_EMAIL = "TardiGen <tardigen.contact@gmail.com>"
```

Then define the login and password as environment variables on the server.
**Never write the password in the code and never push it to GitHub.**

```bash
export EMAIL_HOST_USER="tardigen.contact@gmail.com"
export EMAIL_HOST_PASSWORD="the-app-password"
```