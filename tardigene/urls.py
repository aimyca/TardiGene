from django.contrib.auth import views as auth_views
from django.urls import path
from . import views
from . import accounts_views
from .accounts_forms import ForgotPasswordForm, NewPasswordForm

urlpatterns = [
    path("", views.index, name="home"),
    path("especes/", views.species_list, name="species_list"),
    path("especes/detail/", views.species_detail, name="species_detail"),
    path("genes/", views.gene_list, name="gene_list"),
    path("genes/detail/<str:gene_id>/", views.gene_detail, name="gene_detail"),    
    path("comparaison/", views.comparison, name="comparison"),
    path("analyse-sequences/", views.sequence_analysis, name="sequence_analysis"),
    path("importer/", views.import_data, name="import_data"),
    path("historique/", views.history, name="history"),
    path("aide/", views.help_page, name="help"),
    path("api/especes/verifier/", views.check_species_exists, name="check_species_exists"),
    path("api/ncbi/verifier/", views.check_ncbi_accession, name="check_ncbi_accession"),
    
    # Comptes utilisateurs
    path("compte/inscription/", accounts_views.signup, name="signup"),
    path("compte/connexion/", accounts_views.login_view, name="login"),
    path("compte/deconnexion/", accounts_views.logout_view, name="logout"),
    path("compte/moderation/", accounts_views.moderation, name="moderation"),
    path("compte/verifier-mot-de-passe/", accounts_views.check_password, name="check_password"),

    
    # Mot de passe oublié / réinitialisation du mot de passe
    path("compte/mot-de-passe-oublie/", auth_views.PasswordResetView.as_view(
        template_name="tardigene/accounts/password_reset_form.html",
        email_template_name="tardigene/accounts/password_reset_email.txt",
        subject_template_name="tardigene/accounts/password_reset_subject.txt",
        form_class=ForgotPasswordForm,
    ), name="password_reset"),
    path("compte/mot-de-passe-oublie/envoye/", auth_views.PasswordResetDoneView.as_view(
        template_name="tardigene/accounts/password_reset_done.html",
    ), name="password_reset_done"),
    path("compte/reinitialiser/<uidb64>/<token>/", auth_views.PasswordResetConfirmView.as_view(
        template_name="tardigene/accounts/password_reset_confirm.html",
        form_class=NewPasswordForm,
    ), name="password_reset_confirm"),
    path("compte/reinitialiser/termine/", auth_views.PasswordResetCompleteView.as_view(
        template_name="tardigene/accounts/password_reset_complete.html",
    ), name="password_reset_complete"),
]