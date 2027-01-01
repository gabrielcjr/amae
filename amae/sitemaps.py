from django.contrib.sitemaps import Sitemap
from django.urls import reverse

from missions.models import Missionary, MissionField
from pages.models import Page


class StaticViewSitemap(Sitemap):
    changefreq = "weekly"
    priority = 0.8

    def items(self):
        return [
            "home",
            "mission_field_map",
            "missionary_list",
            "testimonials",
            "faq",
            "contact",
        ]

    def location(self, item):
        return reverse(item)


class MissionFieldSitemap(Sitemap):
    changefreq = "weekly"
    priority = 0.7

    def items(self):
        return MissionField.objects.all()

    def lastmod(self, obj):
        return obj.updated_at

    def location(self, obj):
        return reverse("mission_field_detail", kwargs={"pk": obj.pk})


class MissionarySitemap(Sitemap):
    changefreq = "weekly"
    priority = 0.7

    def items(self):
        return Missionary.objects.filter(is_public=True)

    def lastmod(self, obj):
        return obj.updated_at

    def location(self, obj):
        return reverse("missionary_detail", kwargs={"pk": obj.pk})


class PageSitemap(Sitemap):
    changefreq = "monthly"
    priority = 0.6

    def items(self):
        return Page.objects.filter(is_published=True)

    def lastmod(self, obj):
        return obj.updated_at

    def location(self, obj):
        return reverse("page_detail", kwargs={"slug": obj.slug})


SITEMAPS = {
    "static": StaticViewSitemap,
    "mission_fields": MissionFieldSitemap,
    "missionaries": MissionarySitemap,
    "pages": PageSitemap,
}
