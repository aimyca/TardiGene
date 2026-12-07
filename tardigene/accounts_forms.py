"""
User account forms: sign-up and login.
The e-mail address is used as the login identifier.
"""
from django import forms
from django.contrib.auth import password_validation
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError

# Django password rule messages
PASSWORD_MESSAGES = {
    "password_too_short": "Le mot de passe doit contenir au moins 8 caractères.",
    "password_entirely_numeric": "Ajoutez au moins une lettre : le mot de passe ne peut pas contenir uniquement des chiffres.",
    "password_too_similar": "Le mot de passe doit être différent de votre nom et de votre adresse e-mail.",
    "password_too_common": "Ce mot de passe est trop courant. Choisissez-en un plus difficile à deviner.",
}


class SignupForm(forms.Form):
    first_name = forms.CharField(max_length=150)
    last_name = forms.CharField(max_length=150)
    email = forms.EmailField()
    password1 = forms.CharField(widget=forms.PasswordInput)
    password2 = forms.CharField(widget=forms.PasswordInput)

    LABELS = {
        "first_name": "Prénom", "last_name": "Nom", "email": "Adresse e-mail",
        "password1": "Mot de passe", "password2": "Confirmation du mot de passe",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            field.error_messages["required"] = f"Le champ « {self.LABELS[name]} » est obligatoire."
        self.fields["email"].error_messages["invalid"] = "L'adresse e-mail n'est pas valide."

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(username__iexact=email).exists() or \
                User.objects.filter(email__iexact=email).exists():
            raise ValidationError("Un compte existe déjà avec cette adresse e-mail.")
        return email

    def clean(self):
        data = super().clean()
        password1 = data.get("password1")
        password2 = data.get("password2")

        if password1 and password2 and password1 != password2:
            self.add_error("password2", "Les deux mots de passe ne correspondent pas.")
            return data

        if password1:
            # Django security rules (length, common password...)
            future_user = User(
                username=data.get("email", ""), email=data.get("email", ""),
                first_name=data.get("first_name", ""), last_name=data.get("last_name", ""),
            )
            try:
                password_validation.validate_password(password1, user=future_user)
            except ValidationError as error:
                for problem in error.error_list:
                    self.add_error("password1", PASSWORD_MESSAGES.get(problem.code, problem.messages[0]))
        return data

    def save(self):
        """Creates the account as inactive: it must be approved by a moderator."""
        data = self.cleaned_data
        return User.objects.create_user(
            username=data["email"],
            email=data["email"],
            password=data["password1"],
            first_name=data["first_name"].strip(),
            last_name=data["last_name"].strip(),
            is_active=False,
        )

        

# ---------------------------------------------------------------------------
# Forgotten password (password reset by e-mail)
# ---------------------------------------------------------------------------
from django.contrib.auth.forms import PasswordResetForm, SetPasswordForm


class ForgotPasswordForm(PasswordResetForm):
    """Step 1: the user types his e-mail address to receive a reset link."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["email"].error_messages["required"] = "Le champ « Adresse e-mail » est obligatoire."
        self.fields["email"].error_messages["invalid"] = "L'adresse e-mail n'est pas valide."


class NewPasswordForm(SetPasswordForm):
    """Step 2: the user chooses a new password"""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["new_password1"].error_messages["required"] = "Le champ « Nouveau mot de passe » est obligatoire."
        self.fields["new_password2"].error_messages["required"] = "Le champ « Confirmation » est obligatoire."

    def clean_new_password2(self):
        password1 = self.cleaned_data.get("new_password1")
        password2 = self.cleaned_data.get("new_password2")

        if password1 and password2 and password1 != password2:
            raise ValidationError("Les deux mots de passe ne correspondent pas.", code="password_mismatch")

        if password2:
            try:
                password_validation.validate_password(password2, self.user)
            except ValidationError as error:
                raise ValidationError([
                    PASSWORD_MESSAGES.get(problem.code, problem.messages[0])
                    for problem in error.error_list
                ])
        return password2