"""
Removes the moderator role from an account (the account stays active as a contributor).

    ==> python manage.py remove_moderator email@example.com

Add --delete to delete the whole account instead.
"""
from django.contrib.auth.models import Group, User
from django.core.management.base import BaseCommand, CommandError

GROUP_NAME = "Modérateurs"


class Command(BaseCommand):
    help = "Retire le rôle de modérateur d'un compte TardiGen (ou supprime le compte avec --delete)."

    def add_arguments(self, parser):
        parser.add_argument("email", help="Adresse e-mail du compte.")
        parser.add_argument("--delete", action="store_true",
                            help="Supprimer complètement le compte au lieu de retirer seulement le rôle.")

    def handle(self, *args, **options):
        email = options["email"].strip().lower()
        user = User.objects.filter(username__iexact=email).first()
        if user is None:
            raise CommandError(f"Aucun compte avec l'adresse {email}.")

        if options["delete"]:
            user.delete()
            self.stdout.write(self.style.SUCCESS(f"Le compte {email} a été supprimé."))
            return

        group = Group.objects.filter(name=GROUP_NAME).first()
        if group is None or not user.groups.filter(pk=group.pk).exists():
            self.stdout.write(f"{email} n'est pas modérateur : rien à faire.")
            return

        user.groups.remove(group)
        self.stdout.write(self.style.SUCCESS(
            f"{email} n'est plus modérateur (le compte reste actif comme contributeur)."
        ))
        if user.is_superuser:
            self.stdout.write(self.style.WARNING(
                "Attention : ce compte est superutilisateur, il garde donc tous les droits."
            ))