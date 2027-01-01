from amae.cache_utils import safe_cache_get_or_set

from .models import SITE_IMAGES_CACHE_KEY, OrganizationSettings, SiteImage


def site_images(request):
    images = safe_cache_get_or_set(
        SITE_IMAGES_CACHE_KEY,
        lambda: {img.key: img for img in SiteImage.objects.all()},
        timeout=300,
    )
    return {
        "site_images": images,
        "org_settings": OrganizationSettings.load(),
    }
