"""
Creates (or updates) a moderator account, able to approve new accounts.

python manage.py create_moderator director@u-bordeaux.fr --first-name Marie --last-name Durand

The password is asked at the keyboard if the account does not exist yet.
"""
from getpass import getpass

from django.contrib.auth import password_validation
from django.contrib.auth.models import Group, Permission, User
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

GROUP_NAME = "Modérateurs"


class Command(BaseCommand):
    help = "Crée un compte modérateur qui valide les nouveaux comptes de TardiGen."

    def add_arguments(self, parser):
        parser.add_argument("email", help="Adresse e-mail du modérateur (sert d'identifiant).")
        parser.add_argument("--first-name", default="", help="Prénom")
        parser.add_argument("--last-name", default="", help="Nom")
        parser.add_argument("--password", help="Mot de passe (sinon il est demandé au clavier).")

    def handle(self, *args, **options):
        email = options["email"].strip().lower()

        # Moderators group, with the permission to change (approve) accounts
        group, _ = Group.objects.get_or_create(name=GROUP_NAME)
        permission = Permission.objects.get(content_type__app_label="auth", codename="change_user")
        group.permissions.add(permission)

        user = User.objects.filter(username__iexact=email).first()

        if user is None:
            password = options["password"] or self._ask_password()
            try:
                password_validation.validate_password(password)
            except ValidationError as error:
                raise CommandError("Mot de passe refusé : " + " ".join(error.messages))
            user = User.objects.create_user(
                username=email, email=email, password=password,
                first_name=options["first_name"], last_name=options["last_name"],
            )
            self.stdout.write(f"Compte créé : {email}")
        else:
            self.stdout.write(f"Compte existant : {email}")

        user.is_active = True
        user.save(update_fields=["is_active"])
        user.groups.add(group)

        self.stdout.write(self.style.SUCCESS(
            f"{email} est modérateur : il peut valider les comptes sur /compte/moderation/."
        ))

    def _ask_password(self):
        password = getpass("Mot de passe : ")
        if password != getpass("Confirmation : "):
            raise CommandError("Les deux mots de passe ne correspondent pas.")
        return password