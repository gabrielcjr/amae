from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.db.models.signals import m2m_changed, post_delete, pre_save
from django.dispatch import receiver
from django.utils.translation import gettext_lazy as _

from amae.images import delete_file_safely, validate_image_file

from .countries import COUNTRY_CHOICES


class BrazilianState(models.TextChoices):
    AC = "AC", "Acre"
    AL = "AL", "Alagoas"
    AP = "AP", "Amapá"
    AM = "AM", "Amazonas"
    BA = "BA", "Bahia"
    CE = "CE", "Ceará"
    DF = "DF", "Distrito Federal"
    ES = "ES", "Espírito Santo"
    GO = "GO", "Goiás"
    MA = "MA", "Maranhão"
    MT = "MT", "Mato Grosso"
    MS = "MS", "Mato Grosso do Sul"
    MG = "MG", "Minas Gerais"
    PA = "PA", "Pará"
    PB = "PB", "Paraíba"
    PR = "PR", "Paraná"
    PE = "PE", "Pernambuco"
    PI = "PI", "Piauí"
    RJ = "RJ", "Rio de Janeiro"
    RN = "RN", "Rio Grande do Norte"
    RS = "RS", "Rio Grande do Sul"
    RO = "RO", "Rondônia"
    RR = "RR", "Roraima"
    SC = "SC", "Santa Catarina"
    SP = "SP", "São Paulo"
    SE = "SE", "Sergipe"
    TO = "TO", "Tocantins"


class BrazilianRegion(models.TextChoices):
    NORTE = "Norte", _("North")
    NORDESTE = "Nordeste", _("Northeast")
    CENTRO_OESTE = "Centro-Oeste", _("Central-West")
    SUDESTE = "Sudeste", _("Southeast")
    SUL = "Sul", _("South")


class MissionField(models.Model):
    class Status(models.TextChoices):
        ASSISTED = "assisted", _("Assisted")
        PARTIALLY_ASSISTED = "partially_assisted", _("Partially assisted")
        UNASSISTED = "unassisted", _("Unassisted")

    name = models.CharField(_("Name"), max_length=200)
    description = models.TextField(_("Description"), blank=True)
    country = models.CharField(
        _("Country"),
        max_length=2,
        choices=COUNTRY_CHOICES,
        default="BR",
    )
    region = models.CharField(
        _("Region"), max_length=20, choices=BrazilianRegion.choices, blank=True
    )
    state = models.CharField(
        _("State"), max_length=2, choices=BrazilianState.choices, blank=True
    )
    population = models.PositiveIntegerField(_("Approximate population"), default=0)
    missionaries_needed = models.PositiveIntegerField(
        _("Missionaries needed"),
        default=1,
        help_text=_("Number of missionaries needed to serve this field"),
    )
    status = models.CharField(
        _("Status"),
        max_length=20,
        choices=Status.choices,
        default=Status.UNASSISTED,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        indexes = [
            models.Index(fields=["status", "region", "state"]),
            models.Index(fields=["country", "status"]),
        ]

    def __str__(self):
        return self.name

    def get_current_missionaries_count(self):
        """Retorna o número de missionários atualmente trabalhando neste campo (com adoções ativas)"""
        if not self.pk:
            return 0
        from django.db.models import Q

        return (
            self.missionaries.model.objects.filter(
                Q(adoptions__mission_field=self, adoptions__status="active")
                | Q(
                    mission_fields=self,
                    adoptions__mission_field__isnull=True,
                    adoptions__status="active",
                )
            )
            .distinct()
            .count()
        )

    def get_calculated_status(self):
        """Calcula o status baseado no número de missionários alocados vs necessários"""
        current = self.get_current_missionaries_count()
        needed = self.missionaries_needed

        if current >= needed:
            return self.Status.ASSISTED
        elif current == 0:
            return self.Status.UNASSISTED
        else:
            return self.Status.PARTIALLY_ASSISTED

    def save(self, *args, **kwargs):
        self.status = self.get_calculated_status()
        super().save(*args, **kwargs)


class Location(models.Model):
    mission_field = models.ForeignKey(
        MissionField,
        on_delete=models.CASCADE,
        related_name="locations",
    )
    name = models.CharField(max_length=200)
    latitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        validators=[
            MinValueValidator(Decimal("-90")),
            MaxValueValidator(Decimal("90")),
        ],
    )
    longitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        validators=[
            MinValueValidator(Decimal("-180")),
            MaxValueValidator(Decimal("180")),
        ],
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.mission_field.name})"


class Missionary(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="missionary_profile",
        verbose_name=_("User"),
        help_text=_("Login account linked to this missionary profile"),
    )
    name = models.CharField(_("Name"), max_length=200)
    description = models.TextField(_("Description"), blank=True)
    city = models.CharField(_("City"), max_length=100, blank=True)
    state = models.CharField(
        _("State"), max_length=2, choices=BrazilianState.choices, blank=True
    )
    photo = models.ImageField(
        _("Photo"),
        upload_to="missionaries/",
        blank=True,
        validators=[validate_image_file],
    )
    mission_fields = models.ManyToManyField(
        MissionField,
        related_name="missionaries",
        blank=True,
        verbose_name=_("Mission fields"),
    )
    is_public = models.BooleanField(
        _("Show on public site"),
        default=False,
        help_text=_("Defines if the missionary appears on the public site listing"),
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _("Missionary")
        verbose_name_plural = _("Missionaries")
        ordering = ["name"]
        indexes = [
            models.Index(fields=["is_public", "state"]),
            models.Index(fields=["is_public", "name"]),
        ]

    def __str__(self):
        return self.name


class Investor(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="investor_profile",
        verbose_name=_("User"),
        help_text=_("Login account linked to this investor profile"),
    )
    name = models.CharField(_("Name"), max_length=200)
    city = models.CharField(_("City"), max_length=100, blank=True)
    state = models.CharField(
        _("State"), max_length=2, choices=BrazilianState.choices, blank=True
    )
    contact_email = models.EmailField(_("Contact email"), blank=True)
    contact_phone = models.CharField(_("Contact phone"), max_length=20, blank=True)
    display_full_name = models.BooleanField(
        _("Display full name"),
        default=True,
        help_text=_(
            "If unchecked, only the first and last letters of the name will be displayed publicly"
        ),
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _("Investor")
        verbose_name_plural = _("Investors")
        ordering = ["name"]

    def __str__(self):
        return self.name

    def get_display_name(self):
        """Retorna o nome para exibição pública, respeitando a preferência de privacidade"""
        if self.display_full_name:
            return self.name
        if not self.name:
            return ""
        if len(self.name) == 1:
            return self.name
        return f"{self.name[0]}...{self.name[-1]}"


class Adoption(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", _("Pending")
        ACTIVE = "active", _("Active")
        COMPLETED = "completed", _("Completed")
        CANCELLED = "cancelled", _("Cancelled")

    missionary = models.ForeignKey(
        Missionary,
        on_delete=models.CASCADE,
        related_name="adoptions",
        verbose_name=_("Missionary"),
    )
    investor = models.ForeignKey(
        Investor,
        on_delete=models.CASCADE,
        related_name="adoptions",
        verbose_name=_("Investor"),
    )
    mission_field = models.ForeignKey(
        MissionField,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="adoptions",
        verbose_name=_("Mission Field"),
    )
    monthly_value = models.DecimalField(
        _("Monthly amount (R$)"),
        max_digits=10,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    start_date = models.DateField(_("Start date"))
    end_date = models.DateField(_("End date"), null=True, blank=True)
    status = models.CharField(
        _("Status"),
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _("Adoption")
        verbose_name_plural = _("Adoptions")
        ordering = ["-start_date"]
        indexes = [
            models.Index(fields=["status", "missionary"]),
            models.Index(fields=["status", "investor"]),
            models.Index(fields=["status", "mission_field"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["investor", "missionary", "mission_field"],
                condition=Q(status__in=["pending", "active"]),
                name="unique_open_adoption_per_field",
            ),
        ]

    def __str__(self):
        return f"{self.investor.name} -> {self.missionary.name}"

    def clean(self):
        super().clean()
        errors = {}
        if self.monthly_value is not None and self.monthly_value < 0:
            errors["monthly_value"] = _("Monthly amount cannot be negative.")
        if self.start_date and self.end_date and self.end_date < self.start_date:
            errors["end_date"] = _("End date cannot be earlier than start date.")
        if errors:
            raise ValidationError(errors)

    def update_related_mission_fields(self):
        fields = set()
        if self.mission_field_id:
            fields.add(self.mission_field)
        else:
            if self.missionary_id:
                for field in self.missionary.mission_fields.all():
                    fields.add(field)

        for field in fields:
            field.status = field.get_calculated_status()
            MissionField.objects.filter(pk=field.pk).update(status=field.status)

    def save(self, *args, **kwargs):
        update_fields = kwargs.get("update_fields")
        status_relevant_fields = {
            "status",
            "mission_field",
            "mission_field_id",
            "missionary",
            "missionary_id",
        }
        needs_status_recalc = update_fields is None or bool(
            set(update_fields) & status_relevant_fields
        )

        old_mission_field_id = None
        if self.pk and needs_status_recalc:
            old_instance = Adoption.objects.filter(pk=self.pk).first()
            if old_instance:
                old_mission_field_id = old_instance.mission_field_id

        super().save(*args, **kwargs)

        if not needs_status_recalc:
            return

        self.update_related_mission_fields()

        if old_mission_field_id and old_mission_field_id != self.mission_field_id:
            old_field = MissionField.objects.filter(pk=old_mission_field_id).first()
            if old_field:
                old_field.status = old_field.get_calculated_status()
                MissionField.objects.filter(pk=old_field.pk).update(
                    status=old_field.status
                )


class MissionFieldRequest(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", _("Pending")
        APPROVED = "approved", _("Approved")
        REJECTED = "rejected", _("Rejected")

    missionary = models.ForeignKey(
        Missionary,
        on_delete=models.CASCADE,
        related_name="field_requests",
        verbose_name=_("Missionary"),
    )
    mission_field = models.ForeignKey(
        MissionField,
        on_delete=models.CASCADE,
        related_name="requests",
        verbose_name=_("Mission Field"),
    )
    status = models.CharField(
        _("Status"),
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )
    message = models.TextField(
        _("Message"),
        blank=True,
        help_text=_(
            "Optional message from the missionary about interest in this field"
        ),
    )
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(_("Reviewed at"), null=True, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_field_requests",
        verbose_name=_("Reviewed by"),
    )

    class Meta:
        verbose_name = _("Mission Field Request")
        verbose_name_plural = _("Mission Field Requests")
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["missionary", "mission_field"],
                name="unique_missionary_field_request",
            ),
        ]

    def __str__(self):
        return f"{self.missionary.name} -> {self.mission_field.name} ({self.get_status_display()})"

    def save(self, *args, **kwargs):
        old_status = None
        if self.pk:
            old_instance = MissionFieldRequest.objects.filter(pk=self.pk).first()
            if old_instance:
                old_status = old_instance.status

        super().save(*args, **kwargs)

        status_changed_to_approved = (
            self.status == self.Status.APPROVED and old_status != self.Status.APPROVED
        )
        status_changed_from_approved = (
            old_status == self.Status.APPROVED and self.status != self.Status.APPROVED
        )

        field_needs_update = False

        if status_changed_to_approved:
            self.missionary.mission_fields.add(self.mission_field)
            field_needs_update = True
        elif status_changed_from_approved:
            self.missionary.mission_fields.remove(self.mission_field)
            field_needs_update = True

        if field_needs_update and self.mission_field_id:
            field = self.mission_field
            field.status = field.get_calculated_status()
            MissionField.objects.filter(pk=field.pk).update(status=field.status)


class FieldUpdate(models.Model):
    missionary = models.ForeignKey(
        Missionary,
        on_delete=models.CASCADE,
        related_name="updates",
        verbose_name=_("Missionary"),
    )
    mission_field = models.ForeignKey(
        MissionField,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="updates",
        verbose_name=_("Mission Field"),
    )
    title = models.CharField(_("Title"), max_length=200)
    content = models.TextField(_("Update content"))
    prayer_requests = models.TextField(_("Prayer requests"), blank=True)
    photo = models.ImageField(
        _("Photo"),
        upload_to="field_updates/",
        blank=True,
        validators=[validate_image_file],
    )
    is_public = models.BooleanField(
        _("Visible publicly"),
        default=True,
        help_text=_(
            "If unchecked, only investors supporting this missionary can see this update"
        ),
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = _("Field Update")
        verbose_name_plural = _("Field Updates")
        indexes = [
            models.Index(fields=["missionary", "-created_at"]),
            models.Index(fields=["mission_field", "is_public", "-created_at"]),
        ]

    def __str__(self):
        return f"{self.title} - {self.missionary.name}"


def _recalculate_mission_fields(field_ids):
    for field in MissionField.objects.filter(pk__in=field_ids):
        new_status = field.get_calculated_status()
        if field.status != new_status:
            MissionField.objects.filter(pk=field.pk).update(status=new_status)


@receiver(post_delete, sender=Adoption)
def _recalculate_status_on_adoption_delete(sender, instance, **kwargs):
    """Ensure MissionField.status stays consistent on single and bulk Adoption deletes."""
    if instance.mission_field_id:
        _recalculate_mission_fields([instance.mission_field_id])
    elif instance.missionary_id:
        field_ids = list(
            MissionField.objects.filter(
                missionaries__pk=instance.missionary_id
            ).values_list("pk", flat=True)
        )
        if field_ids:
            _recalculate_mission_fields(field_ids)


@receiver(m2m_changed, sender=Missionary.mission_fields.through)
def _recalculate_status_on_missionary_fields_change(
    sender, instance, action, reverse, pk_set, **kwargs
):
    """Ensure MissionField.status stays consistent when Missionary.mission_fields changes."""
    if action == "pre_clear":
        if reverse:
            instance._cleared_field_ids = [instance.pk]
        else:
            instance._cleared_field_ids = list(
                instance.mission_fields.values_list("pk", flat=True)
            )
    elif action == "post_clear":
        field_ids = getattr(instance, "_cleared_field_ids", None)
        if field_ids:
            _recalculate_mission_fields(field_ids)
            del instance._cleared_field_ids
    elif action in ("post_add", "post_remove"):
        if reverse:
            _recalculate_mission_fields([instance.pk])
        elif pk_set:
            _recalculate_mission_fields(pk_set)


@receiver(pre_save, sender=Missionary)
def _cleanup_replaced_missionary_photo(sender, instance, **kwargs):
    if not instance.pk:
        return
    old = Missionary.objects.filter(pk=instance.pk).only("photo").first()
    if (
        old
        and old.photo
        and old.photo.name != (instance.photo.name if instance.photo else "")
    ):
        delete_file_safely(old.photo)


@receiver(post_delete, sender=Missionary)
def _cleanup_deleted_missionary_photo(sender, instance, **kwargs):
    delete_file_safely(instance.photo)


@receiver(pre_save, sender=FieldUpdate)
def _cleanup_replaced_update_photo(sender, instance, **kwargs):
    if not instance.pk:
        return
    old = FieldUpdate.objects.filter(pk=instance.pk).only("photo").first()
    if (
        old
        and old.photo
        and old.photo.name != (instance.photo.name if instance.photo else "")
    ):
        delete_file_safely(old.photo)


@receiver(post_delete, sender=FieldUpdate)
def _cleanup_deleted_update_photo(sender, instance, **kwargs):
    delete_file_safely(instance.photo)
