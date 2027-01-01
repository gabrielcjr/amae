import pytest
from django.core.cache import cache
from django.test import RequestFactory, override_settings
from django.urls import reverse

from amae.middleware.rate_limit import (
    get_client_ip,
    is_rate_limited,
    parse_rate,
    ratelimit,
)


@pytest.fixture(autouse=True)
def clear_cache():
    cache.clear()
    yield
    cache.clear()


def test_parse_rate():
    assert parse_rate("100/m") == (100, 60)
    assert parse_rate("10/s") == (10, 1)
    assert parse_rate("500/h") == (500, 3600)
    assert parse_rate("1000/d") == (1000, 86400)
    assert parse_rate("invalid") == (100, 60)
    assert parse_rate("") == (100, 60)


def test_get_client_ip():
    factory = RequestFactory()

    req1 = factory.get("/", REMOTE_ADDR="192.168.1.1")
    assert get_client_ip(req1) == "192.168.1.1"

    # With 1 trusted reverse proxy (default), the rightmost XFF entry is the real client IP
    # appended by the proxy, preventing spoofing via leftmost client-supplied entries.
    req2 = factory.get("/", HTTP_X_FORWARDED_FOR="1.2.3.4, 70.41.3.18")
    assert get_client_ip(req2) == "70.41.3.18"

    with override_settings(RATELIMIT_TRUSTED_PROXIES=0):
        req3 = factory.get(
            "/", REMOTE_ADDR="10.0.0.5", HTTP_X_FORWARDED_FOR="1.2.3.4, 70.41.3.18"
        )
        assert get_client_ip(req3) == "10.0.0.5"


def test_is_rate_limited():
    key_prefix = "test_func"
    identifier = "127.0.0.1"
    limit = 3
    period = 10

    limited, _ = is_rate_limited(key_prefix, identifier, limit, period)
    assert not limited

    limited, _ = is_rate_limited(key_prefix, identifier, limit, period)
    assert not limited

    limited, _ = is_rate_limited(key_prefix, identifier, limit, period)
    assert not limited

    # 4th request exceeds limit of 3
    limited, retry_after = is_rate_limited(key_prefix, identifier, limit, period)
    assert limited
    assert retry_after > 0


@pytest.mark.django_db
@override_settings(RATELIMIT_ENABLE=True, RATELIMIT_GLOBAL_RATE="3/m")
def test_global_rate_limit_middleware(client):
    url = reverse("home")

    # 3 allowed requests
    for _ in range(3):
        response = client.get(url)
        assert response.status_code == 200

    # 4th request rate limited
    response = client.get(url)
    assert response.status_code == 429
    assert "Retry-After" in response.headers
    assert "Muitas requisições" in response.content.decode("utf-8")


@pytest.mark.django_db
@override_settings(RATELIMIT_ENABLE=True, RATELIMIT_AUTH_RATE="2/m")
def test_auth_rate_limit_middleware(client):
    url = reverse("login")

    # 2 allowed requests
    for _ in range(2):
        response = client.get(url)
        assert response.status_code == 200

    # 3rd request rate limited on auth endpoint
    response = client.get(url)
    assert response.status_code == 429
    assert "Retry-After" in response.headers


@pytest.mark.django_db
@override_settings(RATELIMIT_ENABLE=True, RATELIMIT_GLOBAL_RATE="1/m")
def test_htmx_rate_limit_response(client):
    url = reverse("home")

    # Request 1
    client.get(url)

    # Request 2 with HTMX header
    response = client.get(url, HTTP_HX_REQUEST="true")
    assert response.status_code == 429
    assert response.headers["Content-Type"].startswith("text/html")
    assert "<div class='p-4 bg-red-100" in response.content.decode("utf-8")


@pytest.mark.django_db
@override_settings(RATELIMIT_ENABLE=False, RATELIMIT_GLOBAL_RATE="1/m")
def test_rate_limit_disabled(client):
    url = reverse("home")

    for _ in range(5):
        response = client.get(url)
        assert response.status_code == 200


def test_ratelimit_decorator():
    factory = RequestFactory()

    @ratelimit(rate="2/m", group="decorator_test")
    def sample_view(request):
        from django.http import HttpResponse

        return HttpResponse("OK")

    req = factory.get("/")
    assert sample_view(req).status_code == 200
    assert sample_view(req).status_code == 200

    res_blocked = sample_view(req)
    assert res_blocked.status_code == 429
    assert "Retry-After" in res_blocked.headers


@pytest.mark.django_db
@override_settings(RATELIMIT_ENABLE=True, RATELIMIT_GLOBAL_RATE="1/m")
def test_healthz_endpoint_and_exempt_from_rate_limit(client):
    for _ in range(3):
        resp = client.get(reverse("healthz"))
        assert resp.status_code == 200
        assert resp.json() == {"status": "ok"}

    ready_resp = client.get(f"{reverse('healthz')}?ready=1")
    assert ready_resp.status_code == 200
    assert ready_resp.json() == {"status": "ok"}


@pytest.mark.django_db
@override_settings(RATELIMIT_ENABLE=True, RATELIMIT_AUTH_RATE="1/m")
def test_admin_login_uses_auth_rate_limit(client):
    assert client.get("/admin/login/").status_code == 200
    assert client.get("/admin/login/").status_code == 429


@pytest.mark.django_db
@override_settings(RATELIMIT_ENABLE=True, RATELIMIT_STRICT_RATE="1/m")
def test_contact_post_uses_strict_rate_limit(client):
    payload = {
        "name": "Test",
        "email": "test@example.com",
        "subject": "Hi",
        "message": "Hello",
    }
    assert client.post(reverse("contact"), payload).status_code == 302
    assert client.post(reverse("contact"), payload).status_code == 429


def test_rate_limiter_fails_open_when_cache_down():
    from unittest.mock import patch

    with patch(
        "amae.middleware.rate_limit.cache.add",
        side_effect=ConnectionError("redis down"),
    ):
        limited, retry_after = is_rate_limited("global", "ip_1.2.3.4", 1, 60)
        assert limited is False
        assert retry_after == 0


def test_safe_cache_falls_back_on_error():
    from unittest.mock import patch

    from amae.cache_utils import safe_cache_get_or_set

    with (
        patch("amae.cache_utils.cache.get", side_effect=ConnectionError("redis down")),
        patch("amae.cache_utils.cache.set", side_effect=ConnectionError("redis down")),
    ):
        result = safe_cache_get_or_set("k", lambda: {"ok": True}, timeout=60)
        assert result == {"ok": True}


@pytest.mark.django_db
def test_robots_sitemap_and_csp_headers(client, mission_field, missionary):
    from missions.models import Missionary

    Missionary.objects.create(name="Hidden Missionary", is_public=False)

    home_resp = client.get(reverse("home"))
    assert home_resp.status_code == 200
    assert "Content-Security-Policy" in home_resp.headers

    robots_resp = client.get(reverse("robots_txt"))
    assert robots_resp.status_code == 200
    body = robots_resp.content.decode()
    assert "Disallow: /admin/" in body
    assert "Sitemap:" in body

    sitemap_resp = client.get("/sitemap.xml")
    assert sitemap_resp.status_code == 200
    xml = sitemap_resp.content.decode()
    assert f"/missionaries/{missionary.pk}/" in xml
    assert f"/mission-fields/{mission_field.pk}/" in xml
    assert "Hidden Missionary" not in xml


def test_base_template_static_assets_exist():
    from django.contrib.staticfiles import finders

    for asset in (
        "favicon.ico",
        "favicon.png",
        "apple-touch-icon.png",
        "css/output.css",
        "images/amae-logo.png",
        "django_htmx/htmx-2.min.js",
    ):
        assert finders.find(asset) is not None, f"Missing static asset: {asset}"
