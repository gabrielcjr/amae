from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _


class TransactionType(models.TextChoices):
    INCOME = "income", _("Income")
    EXPENSE = "expense", _("Expense")


class FinancialCategory(models.Model):
    name = models.CharField(_("Name"), max_length=200)
    type = models.CharField(
        _("Type"),
        max_length=10,
        choices=TransactionType.choices,
    )
    order = models.PositiveIntegerField(_("Order"), default=0)
    is_active = models.BooleanField(_("Active"), default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["type", "order"]
        verbose_name = _("Financial Category")
        verbose_name_plural = _("Financial Categories")

    def __str__(self):
        return f"{self.name} ({self.get_type_display()})"


class Transaction(models.Model):
    type = models.CharField(
        _("Type"),
        max_length=10,
        choices=TransactionType.choices,
    )
    category = models.ForeignKey(
        FinancialCategory,
        on_delete=models.PROTECT,
        related_name="transactions",
        verbose_name=_("Category"),
    )
    adoption = models.ForeignKey(
        "missions.Adoption",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="transactions",
        verbose_name=_("Adoption"),
    )
    description = models.CharField(_("Description"), max_length=300)
    amount = models.DecimalField(
        _("Amount (R$)"),
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    date = models.DateField(_("Date"))
    reference_month = models.PositiveIntegerField(
        _("Reference month"),
        validators=[MinValueValidator(1), MaxValueValidator(12)],
    )
    reference_year = models.PositiveIntegerField(
        _("Reference year"),
        validators=[MinValueValidator(2000), MaxValueValidator(2100)],
    )
    notes = models.TextField(_("Notes"), blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-date", "-created_at"]
        verbose_name = _("Transaction")
        verbose_name_plural = _("Transactions")
        indexes = [
            models.Index(fields=["type", "reference_year", "reference_month"]),
            models.Index(fields=["type", "adoption"]),
            models.Index(fields=["date"]),
        ]

    def __str__(self):
        return f"{self.get_type_display()} - {self.description} - R$ {self.amount}"

    def clean(self):
        super().clean()
        errors = {}
        if self.type and self.category_id:
            if self.type != self.category.type:
                errors["type"] = _("Transaction type must match the category type.")
        if self.amount is not None and self.amount <= 0:
            errors["amount"] = _("Amount must be greater than zero.")
        if self.reference_month is not None and not (1 <= self.reference_month <= 12):
            errors["reference_month"] = _("Reference month must be between 1 and 12.")
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.clean()
        super().save(*args, **kwargs)
