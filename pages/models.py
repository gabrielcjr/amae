from django.db import models
from django.db.models.signals import post_delete, post_save, pre_save
from django.dispatch import receiver
from django.utils.translation import gettext_lazy as _

from amae.cache_utils import safe_cache_delete, safe_cache_get, safe_cache_set
from amae.images import delete_file_safely, validate_image_file

SITE_IMAGES_CACHE_KEY = "pages:site_images"
ORG_SETTINGS_CACHE_KEY = "pages:organization_settings"


class Page(models.Model):
    title = models.CharField(_("Title"), max_length=200)
    slug = models.SlugField(unique=True)
    content = models.TextField(_("Content"))
    is_published = models.BooleanField(_("Published"), default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["title"]
        verbose_name = _("Page")
        verbose_name_plural = _("Pages")
        indexes = [models.Index(fields=["is_published", "slug"])]

    def __str__(self):
        return self.title


class FAQ(models.Model):
    question = models.CharField(_("Question"), max_length=300)
    answer = models.TextField(_("Answer"))
    category = models.CharField(_("Category"), max_length=100)
    order = models.PositiveIntegerField(_("Order"), default=0)
    is_published = models.BooleanField(_("Published"), default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["category", "order"]
        verbose_name = _("FAQ")
        verbose_name_plural = _("FAQs")
        indexes = [models.Index(fields=["is_published", "category", "order"])]

    def __str__(self):
        return self.question


class Testimonial(models.Model):
    author_name = models.CharField(_("Author name"), max_length=200)
    author_role = models.CharField(_("Role"), max_length=200, blank=True)
    content = models.TextField(_("Testimonial"))
    mission_field = models.ForeignKey(
        "missions.MissionField",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name=_("Mission field"),
    )
    is_published = models.BooleanField(_("Published"), default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = _("Testimonial")
        verbose_name_plural = _("Testimonials")
        indexes = [models.Index(fields=["is_published", "-created_at"])]

    def __str__(self):
        return f"{self.author_name} - {self.author_role}"


class SiteImage(models.Model):
    key = models.SlugField(
        _("Identifier"), unique=True, help_text=_("E.g.: home_hero, login_side")
    )
    description = models.CharField(
        _("Description"), max_length=200, help_text=_("Where this image is used")
    )
    image = models.ImageField(
        _("Image (upload)"),
        upload_to="site/",
        blank=True,
        validators=[validate_image_file],
    )
    external_url = models.URLField(
        _("External URL"), blank=True, help_text=_("External image URL (e.g. Unsplash)")
    )
    alt_text = models.CharField(_("Alt text"), max_length=300, blank=True)

    class Meta:
        ordering = ["key"]
        verbose_name = _("Site Image")
        verbose_name_plural = _("Site Images")

    def __str__(self):
        return f"{self.key} - {self.description}"

    @property
    def url(self):
        if self.image:
            return self.image.url
        return self.external_url


class ContactMessage(models.Model):
    name = models.CharField(_("Name"), max_length=200)
    email = models.EmailField(_("Email"))
    subject = models.CharField(_("Subject"), max_length=300)
    message = models.TextField(_("Message"))
    is_read = models.BooleanField(_("Read"), default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = _("Contact Message")
        verbose_name_plural = _("Contact Messages")

    def __str__(self):
        return f"{self.name} - {self.subject}"


class OrganizationSettings(models.Model):
    name = models.CharField(
        _("Organization name"),
        max_length=250,
        default="AGÊNCIA MISSIONÁRIA DE AMPARO AOS EXCLUÍDOS",
    )
    short_name = models.CharField(_("Short name"), max_length=50, default="AMAE")
    cnpj = models.CharField(_("CNPJ"), max_length=30, default="55.934.659/0001-07")
    pix_key = models.CharField(
        _("PIX key"), max_length=150, default="55.934.659/0001-07", blank=True
    )
    bank_name = models.CharField(
        _("Bank name"), max_length=100, default="Banco do Brasil", blank=True
    )
    bank_agency = models.CharField(
        _("Bank agency"), max_length=30, default="3128-3", blank=True
    )
    bank_account = models.CharField(
        _("Bank account"), max_length=30, default="109.277-4", blank=True
    )
    president_name = models.CharField(
        _("President / Signer name"),
        max_length=200,
        default="Antônio Delson C. de Jesus",
        blank=True,
    )
    president_role = models.CharField(
        _("President / Signer role"),
        max_length=100,
        default="Presidente da AMAE",
        blank=True,
    )
    receipt_city = models.CharField(
        _("Receipt city"), max_length=100, default="FSA", blank=True
    )
    address = models.TextField(
        _("Address"),
        blank=True,
        default="",
        help_text=_("Institutional address displayed on the Contact page"),
    )
    email = models.EmailField(
        _("Contact email"),
        default="contato@amae.org.br",
        blank=True,
    )
    phone = models.CharField(
        _("Contact phone"),
        max_length=30,
        blank=True,
        default="",
    )
    office_hours = models.TextField(
        _("Office hours"),
        blank=True,
        default="",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _("Organization Settings")
        verbose_name_plural = _("Organization Settings")

    def __str__(self):
        return self.short_name or self.name

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def load(cls):
        cached = safe_cache_get(ORG_SETTINGS_CACHE_KEY)
        if cached is not None:
            return cached
        obj = cls.objects.filter(pk=1).first()
        if obj is None:
            obj = cls(pk=1)
        safe_cache_set(ORG_SETTINGS_CACHE_KEY, obj, timeout=300)
        return obj


@receiver([post_save, post_delete], sender=SiteImage)
def _invalidate_site_images_cache(sender, **kwargs):
    safe_cache_delete(SITE_IMAGES_CACHE_KEY)


@receiver(pre_save, sender=SiteImage)
def _cleanup_replaced_site_image(sender, instance, **kwargs):
    if not instance.pk:
        return
    old = SiteImage.objects.filter(pk=instance.pk).only("image").first()
    if (
        old
        and old.image
        and old.image.name != (instance.image.name if instance.image else "")
    ):
        delete_file_safely(old.image)


@receiver(post_delete, sender=SiteImage)
def _cleanup_deleted_site_image(sender, instance, **kwargs):
    delete_file_safely(instance.image)


@receiver([post_save, post_delete], sender=OrganizationSettings)
def _invalidate_org_settings_cache(sender, **kwargs):
    safe_cache_delete(ORG_SETTINGS_CACHE_KEY)
