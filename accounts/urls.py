from django.contrib.auth import views as auth_views
from django.urls import path

from . import views
from .forms import CaseInsensitiveAuthenticationForm

urlpatterns = [
    path("register/investor/", views.register_investor, name="register_investor"),
    path("register/missionary/", views.register_missionary, name="register_missionary"),
    path("verify-email/<str:token>/", views.verify_email, name="verify_email"),
    path(
        "resend-verification/",
        views.resend_verification,
        name="resend_verification",
    ),
    path("account/export-data/", views.export_my_data, name="export_my_data"),
    path("account/delete/", views.delete_account, name="delete_account"),
    path(
        "login/",
        auth_views.LoginView.as_view(
            template_name="accounts/login.html",
            authentication_form=CaseInsensitiveAuthenticationForm,
            redirect_authenticated_user=True,
        ),
        name="login",
    ),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path(
        "password-reset/",
        auth_views.PasswordResetView.as_view(
            template_name="accounts/password_reset_form.html",
        ),
        name="password_reset",
    ),
    path(
        "password-reset/done/",
        auth_views.PasswordResetDoneView.as_view(
            template_name="accounts/password_reset_done.html",
        ),
        name="password_reset_done",
    ),
    path(
        "reset/<uidb64>/<token>/",
        auth_views.PasswordResetConfirmView.as_view(
            template_name="accounts/password_reset_confirm.html",
        ),
        name="password_reset_confirm",
    ),
    path(
        "reset/done/",
        auth_views.PasswordResetCompleteView.as_view(
            template_name="accounts/password_reset_complete.html",
        ),
        name="password_reset_complete",
    ),
    path(
        "password-change/",
        auth_views.PasswordChangeView.as_view(
            template_name="accounts/password_change_form.html",
        ),
        name="password_change",
    ),
    path(
        "password-change/done/",
        auth_views.PasswordChangeDoneView.as_view(
            template_name="accounts/password_change_done.html",
        ),
        name="password_change_done",
    ),
]
