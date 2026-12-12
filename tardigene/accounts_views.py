"""
Comptes utilisateurs : inscription, connexion, déconnexion et validation
des nouveaux comptes par un modérateur.

"""
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout, password_validation
from django.contrib.auth.models import Group, User
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .accounts_forms import PASSWORD_MESSAGES, SignupForm
from .contributions import list_contributions


def is_moderator(user):
    return user.is_authenticated and user.has_perm("auth.change_user")


# Inscription
def signup(request):
    if request.user.is_authenticated:
        return redirect("home")

    form = SignupForm(request.POST or None)

    if request.method == "POST" and form.is_valid():
        user = form.save()
        return render(request, "tardigene/accounts/signup_done.html", {"new_user": user})

    return render(request, "tardigene/accounts/signup.html", {"form": form})


# Password check with Django's validators (called by accounts.js while the user is typing)
@require_POST
def check_password(request):
    password = request.POST.get("password", "")
    email = request.POST.get("email", "").strip().lower()
    future_user = User(
        username=email, email=email,
        first_name=request.POST.get("first_name", "").strip(),
        last_name=request.POST.get("last_name", "").strip(),
    )

    errors = []
    if password:
        try:
            password_validation.validate_password(password, user=future_user)
        except ValidationError as error:
            errors = [PASSWORD_MESSAGES.get(problem.code, problem.messages[0])
                      for problem in error.error_list]

    return JsonResponse({"errors": errors})


# Connexion (5 failures from the same address: blocked for 15 minutes)
MAX_LOGIN_FAILURES = 5
LOGIN_BLOCK_SECONDS = 15 * 60


def login_view(request):
    next_url = request.POST.get("next") or request.GET.get("next") or ""
    email = ""
    error = None

    if request.method == "POST":
        email = request.POST.get("email", "").strip().lower()
        password = request.POST.get("password", "")
        account = User.objects.filter(username__iexact=email).first()
        attempts_key = "login-failures:" + request.META.get("REMOTE_ADDR", "")

        if not email or not password:
            error = "Indiquez votre adresse e-mail et votre mot de passe."
        elif cache.get(attempts_key, 0) >= MAX_LOGIN_FAILURES:
            error = ("Trop de tentatives de connexion. "
                     "Réessayez dans quelques minutes.")
        elif account and not account.is_active and account.check_password(password):
            error = ("Votre compte est en attente de validation par un modérateur. "
                     "Vous pourrez vous connecter dès qu'il sera validé.")
        else:
            user = authenticate(request, username=account.username if account else email,
                                password=password)
            if user is not None:
                cache.delete(attempts_key)
                login(request, user)
                messages.success(request, f"Bienvenue {user.first_name or user.username} !")
                if not url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
                    next_url = reverse("home")
                return redirect(next_url)
            cache.set(attempts_key, cache.get(attempts_key, 0) + 1, LOGIN_BLOCK_SECONDS)
            error = "Adresse e-mail ou mot de passe incorrect."

    return render(request, "tardigene/accounts/login.html", {
        "error": error,
        "email": email,
        "next": next_url,
    })


# Déconnexion (POST only: a link or an image cannot log the user out).
# A GET, e.g. the address typed in the browser, goes back to the home page
# instead of showing a blank "405" page.
def logout_view(request):
    if request.method != "POST":
        return redirect("home")
    logout(request)
    messages.success(request, "Vous êtes déconnecté(e).")
    return redirect("home")


# Validation des comptes par un modérateur
MODERATOR_GROUP = "Modérateurs"


def moderation(request):
    if not request.user.is_authenticated:
        return redirect(reverse("login") + "?next=" + request.path)
    if not is_moderator(request.user):
        messages.error(request, "Cette page est réservée aux modérateurs.")
        return redirect("home")

    if request.method == "POST":
        action = request.POST.get("action")
        user_id = request.POST.get("user_id", "")
        if not user_id.isdigit():
            messages.error(request, "Compte introuvable.")
            return redirect("moderation")
        account = User.objects.filter(pk=user_id).first()
        if account is None:
            messages.error(request, "Compte introuvable.")
            return redirect("moderation")
        name = account.get_full_name() or account.username

        # Administrator accounts are protected, active or not
        if account.is_superuser and action in ("reject", "delete", "make_moderator", "remove_moderator"):
            messages.error(request, "Un compte administrateur ne peut pas être modifié depuis cette page.")
            return redirect("moderation")

        if action in ("approve", "reject"):
            if account.is_active:
                messages.error(request, f"Le compte de {name} est déjà actif.")
            elif action == "approve":
                account.is_active = True
                account.save(update_fields=["is_active"])
                messages.success(request, f"Le compte de {name} a été validé.")
            else:
                account.delete()
                messages.success(request, f"La demande de {name} a été refusée et supprimée.")
            return redirect("moderation")

        # Compte actif: protections des administrateurs et du modérateur 
        if account == request.user:
            messages.error(request, "Vous ne pouvez pas modifier ou supprimer votre propre compte ici.")
            return redirect("moderation")
        if account.is_superuser:
            messages.error(request, "Un compte administrateur ne peut pas être modifié depuis cette page.")
            return redirect("moderation")

        group = Group.objects.filter(name=MODERATOR_GROUP).first()

        if action == "make_moderator" and group:
            account.groups.add(group)
            messages.success(request, f"{name} est maintenant modérateur.")
        elif action == "remove_moderator" and group:
            account.groups.remove(group)
            messages.success(request, f"{name} n'est plus modérateur : son compte reste un compte contributeur.")
        elif action == "delete":
            account.delete()
            messages.success(request, f"Le compte de {name} a été supprimé.")
        else:
            messages.error(request, "Action inconnue.")

        return redirect("moderation")

    return render(request, "tardigene/accounts/moderation.html", {
        "pending": User.objects.filter(is_active=False).order_by("date_joined"),
        "active": User.objects.filter(is_active=True).prefetch_related("groups").order_by("-date_joined"),
        "moderator_group": MODERATOR_GROUP,
        "pending_contributions": sum(
            1 for contribution in list_contributions() if contribution["status"] == "pending"),
    })