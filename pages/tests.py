import pytest
from django.test import RequestFactory

from pages.context_processors import site_images as site_images_processor
from pages.models import ContactMessage, SiteImage

# --- SiteImage.url property ---


@pytest.mark.django_db
class TestSiteImageUrl:
    def test_returns_external_url_when_no_image(self):
        img = SiteImage.objects.create(
            key="test_ext",
            description="Test",
            external_url="https://example.com/photo.jpg",
        )
        assert img.url == "https://example.com/photo.jpg"

    def test_returns_empty_when_neither(self):
        img = SiteImage.objects.create(
            key="test_empty",
            description="Test",
        )
        assert img.url == ""


# --- site_images context processor ---


@pytest.mark.django_db
class TestSiteImagesContextProcessor:
    def test_returns_dict_keyed_by_slug(self):
        SiteImage.objects.create(
            key="hero", description="Hero", external_url="https://x.com/1.jpg"
        )
        SiteImage.objects.create(
            key="logo", description="Logo", external_url="https://x.com/2.jpg"
        )
        factory = RequestFactory()
        request = factory.get("/")
        result = site_images_processor(request)
        images = result["site_images"]
        assert "hero" in images
        assert "logo" in images
        assert images["hero"].key == "hero"

    def test_empty_when_no_images(self):
        factory = RequestFactory()
        request = factory.get("/")
        result = site_images_processor(request)
        assert result["site_images"] == {}


# --- contact view ---


@pytest.mark.django_db
class TestContactView:
    def test_valid_post_redirects_and_shows_success(self, client, mailoutbox):
        response = client.post(
            "/contact/",
            {
                "name": "Teste",
                "email": "teste@test.com",
                "subject": "Assunto",
                "message": "Mensagem de teste",
            },
            follow=True,
        )
        assert response.redirect_chain == [("/contact/?sent=1", 302)]
        assert response.status_code == 200
        assert response.context["success"] is True
        assert ContactMessage.objects.count() == 1
        assert len(mailoutbox) == 1

    def test_honeypot_spam_silently_ignored(self, client):
        response = client.post(
            "/contact/",
            {
                "name": "Bot",
                "email": "bot@spam.com",
                "subject": "Spam",
                "message": "Buy now",
                "website": "http://spam.example",
            },
        )
        assert response.status_code == 302
        assert ContactMessage.objects.count() == 0

    def test_invalid_post_shows_no_success(self, client):
        response = client.post(
            "/contact/",
            {
                "name": "",
                "email": "invalid",
                "subject": "",
                "message": "",
            },
        )
        assert response.status_code == 200
        assert response.context["success"] is False

    def test_success_resets_form(self, client):
        response = client.post(
            "/contact/",
            {
                "name": "Teste",
                "email": "teste@test.com",
                "subject": "Assunto",
                "message": "Mensagem",
            },
            follow=True,
        )
        form = response.context["form"]
        assert not form.is_bound


# --- seed management command ---


@pytest.mark.django_db
class TestSeedCommand:
    def test_loads_fixtures(self):
        from django.core.management import call_command

        call_command("seed", verbosity=0)

    def test_refresh_clears_and_reloads(self):
        from django.core.management import call_command

        call_command("seed", verbosity=0)
        call_command("seed", "--refresh", verbosity=0)


@pytest.mark.django_db
class TestOrganizationSettingsAndTransparency:
    def test_organization_settings_singleton_and_cache(self):
        from pages.models import OrganizationSettings

        default_org = OrganizationSettings.load()
        assert default_org.short_name == "AMAE"

        saved = OrganizationSettings.objects.create(
            name="Nova AMAE", short_name="AMAE-NEW", email="novo@amae.org.br"
        )
        assert saved.pk == 1
        reloaded = OrganizationSettings.load()
        assert reloaded.name == "Nova AMAE"
        assert reloaded.email == "novo@amae.org.br"

    def test_site_images_cache_invalidated_on_save(self):
        factory = RequestFactory()
        request = factory.get("/")
        assert site_images_processor(request)["site_images"] == {}

        SiteImage.objects.create(
            key="banner", description="Banner", external_url="https://x.com/b.jpg"
        )
        assert "banner" in site_images_processor(request)["site_images"]

    def test_transparency_page_includes_live_stats(
        self, client, income_transaction, expense_transaction, mission_field, missionary
    ):
        from pages.models import Page

        Page.objects.create(
            title="Transparência",
            slug="transparencia",
            content="Conteúdo institucional.",
            is_published=True,
        )
        resp = client.get("/transparencia/")
        assert resp.status_code == 200
        stats = resp.context["transparency_stats"]
        assert stats["fields_total"] >= 1
        assert stats["total_income"] == "R$ 500,00"
        assert stats["total_expense"] == "R$ 1.200,00"
        assert len(stats["expense_by_category"]) >= 1

    def test_context_processor_survives_cache_outage(self):
        from unittest.mock import patch

        SiteImage.objects.create(
            key="fallback", description="Fallback", external_url="https://x.com/f.jpg"
        )
        factory = RequestFactory()
        request = factory.get("/")
        with (
            patch("amae.cache_utils.cache.get", side_effect=ConnectionError("down")),
            patch("amae.cache_utils.cache.set", side_effect=ConnectionError("down")),
        ):
            result = site_images_processor(request)
            assert "fallback" in result["site_images"]
            assert result["org_settings"].short_name == "AMAE"

    def test_contact_message_admin_mark_read_unread_actions(self):
        from unittest.mock import patch

        from django.contrib.admin.sites import AdminSite

        from pages.admin import ContactMessageAdmin

        msg = ContactMessage.objects.create(
            name="João", email="j@test.com", subject="Oi", message="Teste"
        )
        admin = ContactMessageAdmin(ContactMessage, AdminSite())
        req = RequestFactory().get("/")
        with patch.object(admin, "message_user"):
            admin.mark_as_read(req, ContactMessage.objects.filter(pk=msg.pk))
            msg.refresh_from_db()
            assert msg.is_read is True

            admin.mark_as_unread(req, ContactMessage.objects.filter(pk=msg.pk))
            msg.refresh_from_db()
            assert msg.is_read is False
