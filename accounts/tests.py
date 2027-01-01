import pytest
from django.contrib.auth.models import User

from accounts.forms import (
    EmailAsUsernameForm,
    InvestorRegisterForm,
    MissionaryRegisterForm,
)

# --- EmailAsUsernameForm (base class) ---


@pytest.mark.django_db
class TestEmailAsUsernameForm:
    def test_email_is_required(self):
        form = EmailAsUsernameForm(
            data={
                "first_name": "Teste",
                "password1": "Str0ngP@ss!",
                "password2": "Str0ngP@ss!",
            }
        )
        assert not form.is_valid()
        assert "email" in form.errors

    def test_username_hidden_and_auto_set(self):
        form = EmailAsUsernameForm(
            data={
                "email": "test@test.com",
                "first_name": "Teste",
                "password1": "Str0ngP@ss!",
                "password2": "Str0ngP@ss!",
            }
        )
        assert form.is_valid(), form.errors
        assert form.cleaned_data["username"] == "test@test.com"

    def test_username_field_is_hidden(self):
        form = EmailAsUsernameForm()
        assert form.fields["username"].widget.input_type == "hidden"

    def test_duplicate_email_rejected(self):
        User.objects.create_user(
            username="existing@test.com", email="existing@test.com", password="pass"
        )
        form = EmailAsUsernameForm(
            data={
                "email": "existing@test.com",
                "first_name": "Teste",
                "password1": "Str0ngP@ss!",
                "password2": "Str0ngP@ss!",
            }
        )
        assert not form.is_valid()
        assert "email" in form.errors
        err_str = str(form.errors["email"]).lower()
        assert "already registered" in err_str or "já está cadastrado" in err_str


# --- InvestorRegisterForm ---


@pytest.mark.django_db
class TestInvestorRegisterForm:
    def test_username_auto_set_to_email(self):
        form = InvestorRegisterForm(
            data={
                "email": "investidor@test.com",
                "first_name": "João Silva",
                "password1": "Str0ngP@ss!",
                "password2": "Str0ngP@ss!",
            }
        )
        assert form.is_valid(), form.errors
        assert form.cleaned_data["username"] == "investidor@test.com"

    def test_email_required(self):
        form = InvestorRegisterForm(
            data={
                "first_name": "João Silva",
                "password1": "Str0ngP@ss!",
                "password2": "Str0ngP@ss!",
            }
        )
        assert not form.is_valid()
        assert "email" in form.errors

    def test_first_name_required(self):
        form = InvestorRegisterForm(
            data={
                "email": "investidor@test.com",
                "password1": "Str0ngP@ss!",
                "password2": "Str0ngP@ss!",
            }
        )
        assert not form.is_valid()
        assert "first_name" in form.errors

    def test_save_creates_user(self):
        form = InvestorRegisterForm(
            data={
                "email": "investidor@test.com",
                "first_name": "João Silva",
                "password1": "Str0ngP@ss!",
                "password2": "Str0ngP@ss!",
            }
        )
        assert form.is_valid()
        user = form.save()
        assert user.username == "investidor@test.com"
        assert user.first_name == "João Silva"
        assert hasattr(user, "investor_profile")
        assert user.investor_profile.name == "João Silva"

    def test_first_name_label(self):
        form = InvestorRegisterForm()
        assert str(form.fields["first_name"].label) in [
            "Investor name",
            "Nome do Investidor",
            "Nome do investidor",
        ]


# --- MissionaryRegisterForm ---


@pytest.mark.django_db
class TestMissionaryRegisterForm:
    def test_username_auto_set_to_email(self):
        form = MissionaryRegisterForm(
            data={
                "email": "joao@test.com",
                "first_name": "João",
                "last_name": "Silva",
                "password1": "Str0ngP@ss!",
                "password2": "Str0ngP@ss!",
            }
        )
        assert form.is_valid(), form.errors
        assert form.cleaned_data["username"] == "joao@test.com"

    def test_last_name_required(self):
        form = MissionaryRegisterForm(
            data={
                "email": "joao@test.com",
                "first_name": "João",
                "password1": "Str0ngP@ss!",
                "password2": "Str0ngP@ss!",
            }
        )
        assert not form.is_valid()
        assert "last_name" in form.errors

    def test_save_creates_user(self):
        form = MissionaryRegisterForm(
            data={
                "email": "joao@test.com",
                "first_name": "João",
                "last_name": "Silva",
                "password1": "Str0ngP@ss!",
                "password2": "Str0ngP@ss!",
            }
        )
        assert form.is_valid()
        user = form.save()
        assert user.username == "joao@test.com"
        assert user.last_name == "Silva"
        assert hasattr(user, "missionary_profile")
        assert user.missionary_profile.name == "João Silva"

    def test_field_labels(self):
        form = MissionaryRegisterForm()
        assert str(form.fields["first_name"].label) in ["First name", "Nome"]
        assert str(form.fields["last_name"].label) in ["Last name", "Sobrenome"]


# --- Registration views ---


@pytest.mark.django_db
class TestRegisterInvestorView:
    def test_post_creates_user_and_logs_in(self, client):
        response = client.post(
            "/register/investor/",
            {
                "email": "investidor@test.com",
                "first_name": "João Silva",
                "password1": "Str0ngP@ss!",
                "password2": "Str0ngP@ss!",
            },
        )
        assert response.status_code == 302
        assert response.url == "/dashboard/"
        user = User.objects.get(username="investidor@test.com")
        assert hasattr(user, "investor_profile")
        assert "_auth_user_id" in client.session

    def test_get_returns_form(self, client):
        response = client.get("/register/investor/")
        assert response.status_code == 200


@pytest.mark.django_db
class TestRegisterMissionaryView:
    def test_post_creates_user_and_logs_in(self, client):
        response = client.post(
            "/register/missionary/",
            {
                "email": "joao@test.com",
                "first_name": "João",
                "last_name": "Silva",
                "password1": "Str0ngP@ss!",
                "password2": "Str0ngP@ss!",
            },
        )
        assert response.status_code == 302
        assert response.url == "/dashboard/"
        user = User.objects.get(username="joao@test.com")
        assert hasattr(user, "missionary_profile")
        assert "_auth_user_id" in client.session


@pytest.mark.django_db
class TestEmailNormalizationAndAuth:
    def test_registration_lowercases_email_and_username(self):
        form = InvestorRegisterForm(
            data={
                "email": "Maria.Silva@Example.COM",
                "first_name": "Maria",
                "password1": "Str0ngP@ss!",
                "password2": "Str0ngP@ss!",
            }
        )
        assert form.is_valid(), form.errors
        user = form.save()
        assert user.username == "maria.silva@example.com"
        assert user.email == "maria.silva@example.com"

    def test_email_over_150_chars_rejected(self):
        long_email = f"{'a' * 145}@example.com"
        form = InvestorRegisterForm(
            data={
                "email": long_email,
                "first_name": "Maria",
                "password1": "Str0ngP@ss!",
                "password2": "Str0ngP@ss!",
            }
        )
        assert not form.is_valid()
        assert "email" in form.errors

    def test_login_is_case_insensitive(self, client):
        User.objects.create_user(
            username="maria@example.com",
            email="maria@example.com",
            password="Str0ngP@ss!",
        )
        response = client.post(
            "/login/",
            {"username": "MARIA@Example.COM", "password": "Str0ngP@ss!"},
        )
        assert response.status_code == 302
        assert "_auth_user_id" in client.session

    def test_authenticated_user_redirected_from_register_and_login(
        self, client, investor_user
    ):
        client.force_login(investor_user)
        assert client.get("/login/").status_code == 302
        assert client.get("/register/investor/").status_code == 302
        assert client.get("/register/missionary/").status_code == 302


@pytest.mark.django_db
class TestPasswordFlowsAndEmailVerification:
    def test_password_reset_view_and_email(self, client, investor_user, mailoutbox):
        resp = client.get("/password-reset/")
        assert resp.status_code == 200

        post_resp = client.post("/password-reset/", {"email": investor_user.email})
        assert post_resp.status_code == 302
        assert post_resp.url == "/password-reset/done/"
        assert len(mailoutbox) == 1

    def test_password_change_requires_login(self, client, investor_user):
        assert client.get("/password-change/").status_code == 302
        client.force_login(investor_user)
        assert client.get("/password-change/").status_code == 200

    def test_email_verification_flow(self, client, mailoutbox):
        from accounts.models import EmailVerification
        from amae.notifications import build_email_verification_token

        resp = client.post(
            "/register/investor/",
            {
                "email": "verify@test.com",
                "first_name": "Verify User",
                "password1": "Str0ngP@ss!",
                "password2": "Str0ngP@ss!",
            },
        )
        assert resp.status_code == 302
        assert len(mailoutbox) == 1

        user = User.objects.get(username="verify@test.com")
        verification = EmailVerification.objects.get(user=user)
        assert verification.is_verified is False

        token = build_email_verification_token(user)
        verify_resp = client.get(f"/verify-email/{token}/")
        assert verify_resp.status_code == 302
        verification.refresh_from_db()
        assert verification.is_verified is True

    def test_invalid_verification_token_does_not_crash(self, client):
        resp = client.get("/verify-email/invalid-token-here/")
        assert resp.status_code == 302

    def test_resend_verification_sends_email(self, client, investor_user, mailoutbox):
        client.force_login(investor_user)
        resp = client.post("/resend-verification/")
        assert resp.status_code == 302
        assert len(mailoutbox) == 1

    def test_login_by_email_when_username_differs(self, client):
        User.objects.create_user(
            username="admin_created_user",
            email="custom.email@example.com",
            password="Str0ngP@ss!",
        )
        resp = client.post(
            "/login/",
            {"username": "CUSTOM.EMAIL@example.com", "password": "Str0ngP@ss!"},
        )
        assert resp.status_code == 302
        assert "_auth_user_id" in client.session

    def test_lgpd_export_my_data_returns_json(
        self, client, linked_investor, adoption, income_transaction
    ):
        import json

        client.force_login(linked_investor.user)
        resp = client.get("/account/export-data/")
        assert resp.status_code == 200
        assert resp["Content-Type"].startswith("application/json")
        data = json.loads(resp.content.decode("utf-8"))
        assert data["account"]["email"] == linked_investor.user.email
        assert data["investor_profile"]["name"] == linked_investor.name
        assert len(data["investor_profile"]["adoptions"]) == 1
        assert len(data["investor_profile"]["contributions"]) == 1

    def test_lgpd_delete_account_requires_password_and_anonymizes(
        self, client, linked_investor
    ):
        user_pk = linked_investor.user.pk
        client.force_login(linked_investor.user)

        bad_resp = client.post("/account/delete/", {"password": "wrong"})
        assert bad_resp.status_code == 200
        assert User.objects.filter(pk=user_pk).exists()

        ok_resp = client.post("/account/delete/", {"password": "testpass123"})
        assert ok_resp.status_code == 302
        assert not User.objects.filter(pk=user_pk).exists()
        linked_investor.refresh_from_db()
        assert linked_investor.user is None
        assert linked_investor.contact_email == ""
        assert linked_investor.contact_phone == ""
        assert linked_investor.display_full_name is False
