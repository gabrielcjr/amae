import csv
import io
from datetime import date
from decimal import Decimal

from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db import transaction as db_transaction
from django.db.models import Sum
from django.forms import Select
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import format_html

from .models import FinancialCategory, Transaction, TransactionType
from .receipt import MONTHS_PT, format_brl


def _csv_safe(value):
    text = "" if value is None else str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{text}"
    return text


class TypeAwareCategorySelect(Select):
    def __init__(self, *args, type_lookup=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.type_lookup = type_lookup or {}

    def create_option(
        self, name, value, label, selected, index, subindex=None, attrs=None
    ):
        option = super().create_option(
            name, value, label, selected, index, subindex, attrs
        )
        pk = getattr(value, "value", value)
        if pk not in (None, ""):
            opt_type = self.type_lookup.get(int(pk))
            if opt_type:
                option["attrs"]["data-type"] = opt_type
        return option


def _pdf_attachment(pdf, filename):
    response = HttpResponse(pdf, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


def _aggregate_financials(queryset):
    income = queryset.filter(type=TransactionType.INCOME).aggregate(
        total=Sum("amount"),
    )["total"] or Decimal("0")
    expense = queryset.filter(type=TransactionType.EXPENSE).aggregate(
        total=Sum("amount"),
    )["total"] or Decimal("0")
    return income, expense, income - expense


def _format_signed_amount(transaction):
    sign = "+" if transaction.type == TransactionType.INCOME else "-"
    return f"{sign} {format_brl(transaction.amount)}"


def _build_filters_description(request):
    parts = []
    params = request.GET

    if params.get("type__exact"):
        label = "Receita" if params["type__exact"] == "income" else "Despesa"
        parts.append(f"Tipo: {label}")
    if params.get("reference_year__exact"):
        parts.append(f"Ano: {params['reference_year__exact']}")
    if params.get("reference_month__exact"):
        parts.append(f"Mês: {params['reference_month__exact']}")

    investor_pk = params.get("adoption__investor__id__exact")
    if investor_pk:
        parts.append(
            _resolve_filter_name("missions.Investor", investor_pk, "Investidor")
        )

    missionary_pk = params.get("adoption__missionary__id__exact")
    if missionary_pk:
        parts.append(
            _resolve_filter_name("missions.Missionary", missionary_pk, "Missionário")
        )

    return " | ".join(parts) if parts else "Todas as transações"


def _resolve_filter_name(model_path, pk, label):
    from django.apps import apps

    app_label, model_name = model_path.split(".")
    model = apps.get_model(app_label, model_name)
    try:
        return f"{label}: {model.objects.get(pk=pk).name}"
    except (model.DoesNotExist, ValueError, TypeError):
        return f"{label}: #{pk}"


@admin.register(FinancialCategory)
class FinancialCategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "type", "order", "is_active")
    list_filter = ("type", "is_active")
    list_editable = ("order", "is_active")
    search_fields = ("name",)


@admin.register(Transaction)
class TransactionAdmin(admin.ModelAdmin):
    list_display = (
        "date",
        "type",
        "category",
        "description",
        "formatted_amount",
        "investor_name",
        "missionary_name",
        "reference",
        "receipt_link",
    )
    list_filter = (
        "type",
        "category",
        "reference_year",
        "reference_month",
        "adoption__investor",
        "adoption__missionary",
    )
    search_fields = (
        "description",
        "notes",
        "adoption__investor__name",
        "adoption__missionary__name",
    )
    date_hierarchy = "date"
    autocomplete_fields = ("adoption",)
    list_per_page = 50
    list_select_related = (
        "category",
        "adoption__investor",
        "adoption__missionary",
        "adoption__mission_field",
    )

    class Media:
        js = ("js/transaction_type_category.js",)

    def get_changeform_initial_data(self, request):
        initial = super().get_changeform_initial_data(request)
        today = date.today()
        initial.setdefault("date", today)
        initial.setdefault("reference_month", today.month)
        initial.setdefault("reference_year", today.year)
        return initial

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "category":
            qs = FinancialCategory.objects.filter(is_active=True)
            type_lookup = {c.pk: c.type for c in qs}
            kwargs["widget"] = TypeAwareCategorySelect(type_lookup=type_lookup)
            kwargs["queryset"] = qs
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path(
                "<int:pk>/receipt/",
                self.admin_site.admin_view(self.receipt_view),
                name="finance_transaction_receipt",
            ),
            path(
                "report/",
                self.admin_site.admin_view(self.report_view),
                name="finance_transaction_report",
            ),
            path(
                "general-report/",
                self.admin_site.admin_view(self.general_report_view),
                name="finance_transaction_general_report",
            ),
            path(
                "export-csv/",
                self.admin_site.admin_view(self.export_csv_view),
                name="finance_transaction_export_csv",
            ),
            path(
                "reconciliation/",
                self.admin_site.admin_view(self.reconciliation_view),
                name="finance_transaction_reconciliation",
            ),
        ]
        return custom_urls + urls

    def receipt_view(self, request, pk):
        if not self.has_view_permission(request):
            raise PermissionDenied

        from .receipt import generate_receipt_pdf

        transaction = get_object_or_404(
            Transaction.objects.select_related("adoption__investor"),
            pk=pk,
            type=TransactionType.INCOME,
        )
        pdf = generate_receipt_pdf(transaction)
        return _pdf_attachment(pdf, f"recibo_{pk}.pdf")

    def report_view(self, request):
        if not self.has_view_permission(request):
            raise PermissionDenied

        cl = self.get_changelist_instance(request)
        queryset = cl.queryset.select_related(
            "category", "adoption__investor", "adoption__missionary"
        )

        income, expense, balance = _aggregate_financials(queryset)

        transactions = list(queryset)
        for transaction in transactions:
            transaction.formatted_amount = _format_signed_amount(transaction)

        today = date.today()
        footer_text = (
            f"Relatório gerado em {today.day:02d} de "
            f"{MONTHS_PT[today.month]} de {today.year}"
        )

        from pages.models import OrganizationSettings

        context = {
            "transactions": transactions,
            "income": format_brl(income),
            "expense": format_brl(expense),
            "balance": format_brl(balance),
            "balance_positive": balance >= 0,
            "filters_description": _build_filters_description(request),
            "footer_text": footer_text,
            "org_settings": OrganizationSettings.load(),
        }
        return TemplateResponse(
            request,
            "admin/finance/transaction/report.html",
            context,
        )

    def general_report_view(self, request):
        if not self.has_view_permission(request):
            raise PermissionDenied

        from .report import generate_general_report_pdf

        cl = self.get_changelist_instance(request)
        queryset = cl.queryset

        expense = queryset.filter(type=TransactionType.EXPENSE).aggregate(
            total=Sum("amount"),
        )["total"] or Decimal("0")

        filters = _build_filters_description(request)
        pdf = generate_general_report_pdf(queryset, expense, filters)
        return _pdf_attachment(pdf, "relatorio_geral.pdf")

    def export_csv_view(self, request):
        if not self.has_view_permission(request):
            raise PermissionDenied

        cl = self.get_changelist_instance(request)
        queryset = cl.queryset.select_related(
            "category", "adoption__investor", "adoption__missionary"
        )

        buffer = io.StringIO()
        buffer.write("\ufeff")
        writer = csv.writer(buffer)
        writer.writerow(
            [
                "Data",
                "Tipo",
                "Categoria",
                "Descrição",
                "Investidor",
                "Missionário",
                "Referência",
                "Valor (R$)",
                "Observações",
            ]
        )
        for tx in queryset:
            writer.writerow(
                [
                    tx.date.strftime("%d/%m/%Y"),
                    _csv_safe(tx.get_type_display()),
                    _csv_safe(tx.category.name),
                    _csv_safe(tx.description),
                    _csv_safe(tx.adoption.investor.name if tx.adoption else ""),
                    _csv_safe(tx.adoption.missionary.name if tx.adoption else ""),
                    f"{tx.reference_month:02d}/{tx.reference_year}",
                    f"{tx.amount:.2f}",
                    _csv_safe(tx.notes),
                ]
            )

        response = HttpResponse(
            buffer.getvalue(), content_type="text/csv; charset=utf-8"
        )
        response["Content-Disposition"] = 'attachment; filename="transacoes.csv"'
        return response

    def reconciliation_view(self, request):
        if not self.has_view_permission(request):
            raise PermissionDenied

        from missions.models import Adoption

        today = date.today()
        try:
            month = int(
                request.GET.get("month") or request.POST.get("month") or today.month
            )
            if not (1 <= month <= 12):
                month = today.month
        except (TypeError, ValueError):
            month = today.month
        try:
            year = int(
                request.GET.get("year") or request.POST.get("year") or today.year
            )
            if not (2000 <= year <= 2100):
                year = today.year
        except (TypeError, ValueError):
            year = today.year

        income_categories = FinancialCategory.objects.filter(
            type=TransactionType.INCOME, is_active=True
        )

        if request.method == "POST":
            if not self.has_add_permission(request):
                raise PermissionDenied
            category_id = request.POST.get("category_id")
            adoption_ids = request.POST.getlist("adoption_ids")
            category = income_categories.filter(pk=category_id).first()
            if not category:
                messages.error(request, "Selecione uma categoria de receita válida.")
            elif not adoption_ids:
                messages.warning(request, "Nenhuma adoção selecionada.")
            else:
                paid_ids = set(
                    Transaction.objects.filter(
                        type=TransactionType.INCOME,
                        reference_month=month,
                        reference_year=year,
                        adoption_id__isnull=False,
                    ).values_list("adoption_id", flat=True)
                )
                adoptions_to_create = Adoption.objects.filter(
                    pk__in=adoption_ids,
                    status=Adoption.Status.ACTIVE,
                    monthly_value__gt=0,
                ).select_related("investor", "missionary", "mission_field")
                created_count = 0
                with db_transaction.atomic():
                    for adoption in adoptions_to_create:
                        if adoption.pk in paid_ids:
                            continue
                        field_part = (
                            f" ({adoption.mission_field.name})"
                            if adoption.mission_field
                            else ""
                        )
                        Transaction.objects.create(
                            type=TransactionType.INCOME,
                            category=category,
                            adoption=adoption,
                            description=(
                                f"Oferta mensal {adoption.investor.name} - "
                                f"{adoption.missionary.name}{field_part}"
                            )[:300],
                            amount=adoption.monthly_value,
                            date=today,
                            reference_month=month,
                            reference_year=year,
                        )
                        created_count += 1
                messages.success(
                    request,
                    f"{created_count} lançamento(s) de receita gerado(s) para {month:02d}/{year}.",
                )
            return redirect(
                f"{reverse('admin:finance_transaction_reconciliation')}?month={month}&year={year}"
            )

        active_adoptions = list(
            Adoption.objects.filter(status=Adoption.Status.ACTIVE)
            .select_related("investor", "missionary", "mission_field")
            .order_by("investor__name", "missionary__name")
        )
        paid_map = {}
        for tx in Transaction.objects.filter(
            type=TransactionType.INCOME,
            reference_month=month,
            reference_year=year,
            adoption_id__isnull=False,
        ):
            paid_map[tx.adoption_id] = (
                paid_map.get(tx.adoption_id, Decimal("0")) + tx.amount
            )

        rows = []
        expected_total = Decimal("0")
        received_total = Decimal("0")
        paid_count = 0
        pending_count = 0

        for adoption in active_adoptions:
            expected_total += adoption.monthly_value
            received = paid_map.get(adoption.pk, Decimal("0"))
            received_total += received
            is_paid = adoption.pk in paid_map
            if is_paid:
                paid_count += 1
            else:
                pending_count += 1
            rows.append(
                {
                    "adoption": adoption,
                    "is_paid": is_paid,
                    "expected_brl": format_brl(adoption.monthly_value),
                    "received_brl": format_brl(received),
                }
            )

        pending_total = max(Decimal("0"), expected_total - received_total)
        context = {
            **self.admin_site.each_context(request),
            "title": f"Conciliação Mensal — {MONTHS_PT[month].capitalize()}/{year}",
            "month": month,
            "year": year,
            "months": list(MONTHS_PT.items()),
            "rows": rows,
            "income_categories": income_categories,
            "can_add": self.has_add_permission(request),
            "expected_total": format_brl(expected_total),
            "received_total": format_brl(received_total),
            "pending_total": format_brl(pending_total),
            "paid_count": paid_count,
            "pending_count": pending_count,
        }
        return TemplateResponse(
            request,
            "admin/finance/transaction/reconciliation.html",
            context,
        )

    @admin.display(description="Recibo")
    def receipt_link(self, obj):
        if obj.type == TransactionType.INCOME:
            url = reverse("admin:finance_transaction_receipt", args=[obj.pk])
            return format_html('<a href="{}">PDF</a>', url)
        return "-"

    @admin.display(description="Valor")
    def formatted_amount(self, obj):
        return _format_signed_amount(obj)

    @admin.display(description="Investidor")
    def investor_name(self, obj):
        if obj.adoption:
            return obj.adoption.investor.name
        return "-"

    @admin.display(description="Missionário")
    def missionary_name(self, obj):
        if obj.adoption:
            return obj.adoption.missionary.name
        return "-"

    @admin.display(description="Referência")
    def reference(self, obj):
        return f"{obj.reference_month:02d}/{obj.reference_year}"

    def changelist_view(self, request, extra_context=None):
        response = super().changelist_view(request, extra_context=extra_context)

        if hasattr(response, "context_data"):
            cl = response.context_data.get("cl")
            if cl:
                income, expense, balance = _aggregate_financials(cl.queryset)
                response.context_data["finance_summary"] = {
                    "income": format_brl(income),
                    "expense": format_brl(expense),
                    "balance": format_brl(balance),
                    "balance_positive": balance >= 0,
                }

        return response
