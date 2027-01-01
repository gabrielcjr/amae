from django.db import DatabaseError, connection
from django.http import HttpResponse, JsonResponse
from django.urls import reverse


def healthz(request):
    """Health check endpoint for Docker/Kubernetes liveness and readiness probes."""
    if request.GET.get("ready") == "1":
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                cursor.fetchone()
        except DatabaseError:
            return JsonResponse(
                {"status": "error", "database": "unavailable"}, status=503
            )
    return JsonResponse({"status": "ok"}, status=200)


def robots_txt(request):
    sitemap_url = request.build_absolute_uri(
        reverse("django.contrib.sitemaps.views.sitemap")
    )
    lines = [
        "User-agent: *",
        "Disallow: /admin/",
        "Disallow: /dashboard/",
        "Disallow: /account/",
        "Disallow: /verify-email/",
        "Disallow: /password-reset/",
        "Disallow: /reset/",
        f"Sitemap: {sitemap_url}",
    ]
    return HttpResponse(
        "\n".join(lines) + "\n", content_type="text/plain; charset=utf-8"
    )
