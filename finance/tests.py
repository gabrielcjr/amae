import datetime
from decimal import Decimal

import pytest
from django.contrib.admin.sites import AdminSite
from django.contrib.auth.models import User
from django.test import RequestFactory

from finance.admin import (
    TransactionAdmin,
    _aggregate_financials,
    _build_filters_description,
    _format_signed_amount,
    _resolve_filter_name,
)
from finance.models import Transaction, TransactionType
from finance.receipt import (
    _int_to_words,
    amount_to_words,
    format_brl,
    generate_receipt_pdf,
)
from finance.report import generate_general_report_pdf

# --- format_brl ---


class TestFormatBrl:
    def test_basic_value(self):
        assert format_brl(Decimal("1234.56")) == "R$ 1.234,56"

    def test_zero(self):
        assert format_brl(Decimal("0.00")) == "R$ 0,00"

    def test_large_value(self):
        assert format_brl(Decimal("1000000.00")) == "R$ 1.000.000,00"

    def test_small_value(self):
        assert format_brl(Decimal("0.01")) == "R$ 0,01"

    def test_no_cents(self):
        assert format_brl(Decimal("500.00")) == "R$ 500,00"


# --- _int_to_words ---


class TestIntToWords:
    def test_zero(self):
        assert _int_to_words(0) == "zero"

    def test_units(self):
        assert _int_to_words(1) == "um"
        assert _int_to_words(5) == "cinco"
        assert _int_to_words(9) == "nove"

    def test_teens(self):
        assert _int_to_words(10) == "dez"
        assert _int_to_words(15) == "quinze"
        assert _int_to_words(19) == "dezenove"

    def test_tens(self):
        assert _int_to_words(20) == "vinte"
        assert _int_to_words(42) == "quarenta e dois"
        assert _int_to_words(99) == "noventa e nove"

    def test_hundred_exact(self):
        assert _int_to_words(100) == "cem"

    def test_hundreds(self):
        assert _int_to_words(101) == "cento e um"
        assert _int_to_words(200) == "duzentos"
        assert _int_to_words(350) == "trezentos e cinquenta"
        assert _int_to_words(999) == "novecentos e noventa e nove"

    def test_thousands(self):
        assert _int_to_words(1000) == "mil"
        assert _int_to_words(1500) == "mil e quinhentos"
        assert _int_to_words(2000) == "dois mil"
        assert _int_to_words(10000) == "dez mil"
        assert _int_to_words(999999) == (
            "novecentos e noventa e nove mil e novecentos e noventa e nove"
        )


# --- amount_to_words ---


class TestAmountToWords:
    def test_zero(self):
        assert amount_to_words(Decimal("0.00")) == "Zero reais"

    def test_one_real(self):
        assert amount_to_words(Decimal("1.00")) == "Um real"

    def test_reais(self):
        assert amount_to_words(Decimal("200.00")) == "Duzentos reais"

    def test_centavos_only(self):
        assert amount_to_words(Decimal("0.50")) == "Cinquenta centavos"

    def test_one_centavo(self):
        assert amount_to_words(Decimal("0.01")) == "Um centavo"

    def test_reais_and_centavos(self):
        assert amount_to_words(Decimal("2.50")) == "Dois reais e cinquenta centavos"

    def test_cem_reais(self):
        assert amount_to_words(Decimal("100.00")) == "Cem reais"

    def test_large_amount(self):
        result = amount_to_words(Decimal("1500.75"))
        assert result == "Mil e quinhentos reais e setenta e cinco centavos"


# --- generate_receipt_pdf ---


class TestGenerateReceiptPdf:
    def test_returns_valid_pdf(self, income_transaction):
        buf = generate_receipt_pdf(income_transaction)
        data = buf.read()
        assert len(data) > 0
        assert data[:5] == b"%PDF-"

    def test_without_adoption(self, db, category_income):
        tx = Transaction.objects.create(
            type=TransactionType.INCOME,
            category=category_income,
            description="Doação avulsa",
            amount=Decimal("100.00"),
            date=datetime.date(2025, 3, 1),
            reference_month=3,
            reference_year=2025,
        )
        buf = generate_receipt_pdf(tx)
        assert buf.read()[:5] == b"%PDF-"


# --- _format_signed_amount ---


class TestFormatSignedAmount:
    def test_income_has_plus(self, income_transaction):
        result = _format_signed_amount(income_transaction)
        assert result.startswith("+")
        assert "R$" in result

    def test_expense_has_minus(self, expense_transaction):
        result = _format_signed_amount(expense_transaction)
        assert result.startswith("-")

    def test_br_format(self, db, category_income):
        tx = Transaction.objects.create(
            type=TransactionType.INCOME,
            category=category_income,
            description="test",
            amount=Decimal("1234.56"),
            date=datetime.date(2025, 1, 1),
            reference_month=1,
            reference_year=2025,
        )
        result = _format_signed_amount(tx)
        assert "1.234,56" in result


# --- _aggregate_financials ---


@pytest.mark.django_db
class TestAggregateFinancials:
    def test_returns_correct_totals(self, income_transaction, expense_transaction):
        queryset = Transaction.objects.all()
        income, expense, balance = _aggregate_financials(queryset)
        assert income == Decimal("500.00")
        assert expense == Decimal("1200.00")
        assert balance == Decimal("-700.00")

    def test_empty_queryset(self, db):
        queryset = Transaction.objects.none()
        income, expense, balance = _aggregate_financials(queryset)
        assert income == Decimal("0")
        assert expense == Decimal("0")
        assert balance == Decimal("0")


# --- _build_filters_description ---


@pytest.mark.django_db
class TestBuildFiltersDescription:
    def test_no_filters(self):
        factory = RequestFactory()
        request = factory.get("/")
        assert _build_filters_description(request) == "Todas as transações"

    def test_type_filter(self):
        factory = RequestFactory()
        request = factory.get("/", {"type__exact": "income"})
        result = _build_filters_description(request)
        assert "Tipo: Receita" in result

    def test_year_and_month(self):
        factory = RequestFactory()
        request = factory.get(
            "/", {"reference_year__exact": "2025", "reference_month__exact": "6"}
        )
        result = _build_filters_description(request)
        assert "Ano: 2025" in result
        assert "Mês: 6" in result

    def test_investor_filter(self, investor):
        factory = RequestFactory()
        request = factory.get("/", {"adoption__investor__id__exact": str(investor.pk)})
        result = _build_filters_description(request)
        assert "Investidor: João Silva Investidor" in result

    def test_missionary_filter(self, missionary):
        factory = RequestFactory()
        request = factory.get(
            "/", {"adoption__missionary__id__exact": str(missionary.pk)}
        )
        result = _build_filters_description(request)
        assert "Missionário: João Silva" in result

    def test_nonexistent_investor_shows_pk(self):
        factory = RequestFactory()
        request = factory.get("/", {"adoption__investor__id__exact": "99999"})
        result = _build_filters_description(request)
        assert "Investidor: #99999" in result


# --- _resolve_filter_name ---


@pytest.mark.django_db
class TestResolveFilterName:
    def test_existing_investor(self, investor):
        result = _resolve_filter_name("missions.Investor", investor.pk, "Investidor")
        assert result == "Investidor: João Silva Investidor"

    def test_nonexistent_shows_fallback(self, db):
        result = _resolve_filter_name("missions.Investor", 99999, "Investidor")
        assert result == "Investidor: #99999"


# --- TransactionAdmin custom display methods ---


class TestTransactionAdminMethods:
    @pytest.fixture(autouse=True)
    def setup_admin(self):
        self.admin = TransactionAdmin(Transaction, AdminSite())

    def test_formatted_amount_income_has_plus(self, income_transaction):
        result = self.admin.formatted_amount(income_transaction)
        assert result.startswith("+")
        assert "R$" in result

    def test_formatted_amount_expense_has_minus(self, expense_transaction):
        result = self.admin.formatted_amount(expense_transaction)
        assert result.startswith("-")

    def test_formatted_amount_br_format(self, db, category_income):
        tx = Transaction.objects.create(
            type=TransactionType.INCOME,
            category=category_income,
            description="test",
            amount=Decimal("1234.56"),
            date=datetime.date(2025, 1, 1),
            reference_month=1,
            reference_year=2025,
        )
        result = self.admin.formatted_amount(tx)
        assert "1.234,56" in result

    def test_investor_name_with_adoption(self, income_transaction):
        assert self.admin.investor_name(income_transaction) == "João Silva Investidor"

    def test_investor_name_without_adoption(self, expense_transaction):
        assert self.admin.investor_name(expense_transaction) == "-"

    def test_missionary_name_with_adoption(self, income_transaction):
        assert self.admin.missionary_name(income_transaction) == "João Silva"

    def test_missionary_name_without_adoption(self, expense_transaction):
        assert self.admin.missionary_name(expense_transaction) == "-"

    def test_reference_format(self, income_transaction):
        assert self.admin.reference(income_transaction) == "06/2025"

    def test_receipt_link_income_has_pdf(self, income_transaction):
        html = self.admin.receipt_link(income_transaction)
        assert "href=" in html
        assert "PDF" in html

    def test_receipt_link_expense_is_dash(self, expense_transaction):
        assert self.admin.receipt_link(expense_transaction) == "-"


# --- receipt_view endpoint ---


@pytest.mark.django_db
class TestReceiptView:
    @pytest.fixture(autouse=True)
    def setup(self):
        self.factory = RequestFactory()
        self.admin = TransactionAdmin(Transaction, AdminSite())
        self.staff = User.objects.create_superuser("admin", "a@b.com", "pass")

    def test_income_returns_pdf(self, income_transaction):
        request = self.factory.get("/")
        request.user = self.staff
        response = self.admin.receipt_view(request, income_transaction.pk)
        assert response.status_code == 200
        assert response["Content-Type"] == "application/pdf"
        assert "recibo_" in response["Content-Disposition"]

    def test_expense_returns_404(self, expense_transaction):
        from django.http import Http404

        request = self.factory.get("/")
        request.user = self.staff
        with pytest.raises(Http404):
            self.admin.receipt_view(request, expense_transaction.pk)

    def test_nonexistent_returns_404(self):
        from django.http import Http404

        request = self.factory.get("/")
        request.user = self.staff
        with pytest.raises(Http404):
            self.admin.receipt_view(request, 99999)


# --- changelist_view summary ---


@pytest.mark.django_db
class TestChangelistSummary:
    def test_summary_totals(self, client, income_transaction, expense_transaction):
        user = User.objects.create_superuser("admin", "a@b.com", "pass")
        client.force_login(user)
        response = client.get("/admin/finance/transaction/")
        summary = response.context["finance_summary"]
        assert "R$" in summary["income"]
        assert "R$" in summary["expense"]
        assert "R$" in summary["balance"]
        assert isinstance(summary["balance_positive"], bool)


# --- report_view endpoint (HTML) ---


@pytest.mark.django_db
class TestReportView:
    def test_returns_html(self, client, income_transaction, expense_transaction):
        user = User.objects.create_superuser("admin", "a@b.com", "pass")
        client.force_login(user)
        response = client.get("/admin/finance/transaction/report/")
        assert response.status_code == 200
        assert "text/html" in response["Content-Type"]
        content = response.content.decode()
        assert "RELATÓRIO FINANCEIRO" in content
        assert "R$" in content

    def test_respects_filters(self, client, income_transaction, expense_transaction):
        user = User.objects.create_superuser("admin", "a@b.com", "pass")
        client.force_login(user)
        response = client.get("/admin/finance/transaction/report/?type__exact=income")
        assert response.status_code == 200
        assert "text/html" in response["Content-Type"]


# --- generate_general_report_pdf ---


@pytest.mark.django_db
class TestGenerateGeneralReportPdf:
    def test_returns_valid_pdf(self, income_transaction, expense_transaction):
        qs = Transaction.objects.all()
        buf = generate_general_report_pdf(qs, Decimal("1200.00"))
        data = buf.read()
        assert len(data) > 0
        assert data[:5] == b"%PDF-"

    def test_empty_queryset(self, db):
        qs = Transaction.objects.none()
        buf = generate_general_report_pdf(qs, Decimal("0"), "Sem transações")
        assert buf.read()[:5] == b"%PDF-"

    def test_groups_by_mission_field(
        self,
        db,
        income_transaction,
        expense_transaction,
        category_expense,
        adoption,
        mission_field,
        missionary,
    ):
        missionary.mission_fields.add(mission_field)
        Transaction.objects.create(
            type=TransactionType.EXPENSE,
            category=category_expense,
            adoption=adoption,
            description="Apoio missionário",
            amount=Decimal("500.00"),
            date=datetime.date(2025, 6, 10),
            reference_month=6,
            reference_year=2025,
        )
        qs = Transaction.objects.all()
        buf = generate_general_report_pdf(qs, Decimal("1700.00"))
        data = buf.read()
        assert len(data) > 0
        assert data[:5] == b"%PDF-"


# --- general_report_view endpoint ---


@pytest.mark.django_db
class TestGeneralReportView:
    def test_returns_pdf(self, client, income_transaction, expense_transaction):
        user = User.objects.create_superuser("admin", "a@b.com", "pass")
        client.force_login(user)
        response = client.get("/admin/finance/transaction/general-report/")
        assert response.status_code == 200
        assert response["Content-Type"] == "application/pdf"
        assert "relatorio_geral" in response["Content-Disposition"]

    def test_respects_filters(self, client, income_transaction, expense_transaction):
        user = User.objects.create_superuser("admin", "a@b.com", "pass")
        client.force_login(user)
        response = client.get(
            "/admin/finance/transaction/general-report/?type__exact=expense"
        )
        assert response.status_code == 200
        assert response["Content-Type"] == "application/pdf"


# --- Transaction Validation ---


@pytest.mark.django_db
class TestTransactionValidation:
    def test_clean_raises_error_on_type_mismatch(self, db, category_income):
        from django.core.exceptions import ValidationError

        tx = Transaction(
            type=TransactionType.EXPENSE,
            category=category_income,
            description="Mismatch",
            amount=Decimal("100.00"),
            date=datetime.date(2025, 1, 1),
            reference_month=1,
            reference_year=2025,
        )
        with pytest.raises(ValidationError) as exc_info:
            tx.clean()
        assert "type" in exc_info.value.error_dict

    def test_clean_passes_on_type_match(self, db, category_income):
        tx = Transaction(
            type=TransactionType.INCOME,
            category=category_income,
            description="Match",
            amount=Decimal("100.00"),
            date=datetime.date(2025, 1, 1),
            reference_month=1,
            reference_year=2025,
        )
        tx.clean()  # Should not raise

    def test_clean_rejects_non_positive_amount(self, db, category_income):
        from django.core.exceptions import ValidationError

        tx = Transaction(
            type=TransactionType.INCOME,
            category=category_income,
            description="Negative",
            amount=Decimal("-50.00"),
            date=datetime.date(2025, 1, 1),
            reference_month=1,
            reference_year=2025,
        )
        with pytest.raises(ValidationError) as exc_info:
            tx.clean()
        assert "amount" in exc_info.value.error_dict

    def test_clean_rejects_invalid_reference_month(self, db, category_income):
        from django.core.exceptions import ValidationError

        tx = Transaction(
            type=TransactionType.INCOME,
            category=category_income,
            description="Bad month",
            amount=Decimal("50.00"),
            date=datetime.date(2025, 1, 1),
            reference_month=13,
            reference_year=2025,
        )
        with pytest.raises(ValidationError) as exc_info:
            tx.clean()
        assert "reference_month" in exc_info.value.error_dict


@pytest.mark.django_db
class TestFinanceSecurityAndEdgeCases:
    def test_staff_without_finance_permission_denied(self, client, income_transaction):
        staff = User.objects.create_user(
            username="staff_no_fin", password="pass", is_staff=True
        )
        client.force_login(staff)
        assert (
            client.get(
                f"/admin/finance/transaction/{income_transaction.pk}/receipt/"
            ).status_code
            == 403
        )
        assert client.get("/admin/finance/transaction/report/").status_code == 403
        assert (
            client.get("/admin/finance/transaction/general-report/").status_code == 403
        )

    def test_general_report_pdf_escapes_xml_special_chars(self, db, category_expense):
        Transaction.objects.create(
            type=TransactionType.EXPENSE,
            category=category_expense,
            description="Água & Luz <sede> 100%",
            amount=Decimal("300.00"),
            date=datetime.date(2025, 6, 10),
            reference_month=6,
            reference_year=2025,
        )
        qs = Transaction.objects.all()
        buf = generate_general_report_pdf(
            qs, Decimal("300.00"), "Categoria: A & B <teste>"
        )
        assert buf.read()[:5] == b"%PDF-"

    def test_resolve_filter_name_handles_non_numeric_pk(self):
        assert _resolve_filter_name("missions.Investor", "abc", "Investidor") == (
            "Investidor: #abc"
        )

    def test_int_to_words_exact_hundreds_and_millions(self):
        assert _int_to_words(1100) == "mil e cem"
        assert _int_to_words(2100) == "dois mil e cem"
        assert _int_to_words(1_000_000) == "um milhão"
        assert _int_to_words(2_500_000) == "dois milhões e quinhentos mil"

    def test_amount_to_words_millions_and_negative(self):
        assert amount_to_words(Decimal("1000000.00")) == "Um milhão de reais"
        assert amount_to_words(Decimal("2000000.50")) == (
            "Dois milhões de reais e cinquenta centavos"
        )
        with pytest.raises(ValueError):
            amount_to_words(Decimal("-1.00"))


@pytest.mark.django_db
class TestFinanceCsvAndReconciliation:
    def test_export_csv_returns_utf8_bom_and_sanitizes_formulas(
        self, client, category_income
    ):
        Transaction.objects.create(
            type=TransactionType.INCOME,
            category=category_income,
            description="=CMD|' /C calc'!A0",
            amount=Decimal("100.00"),
            date=datetime.date(2025, 6, 15),
            reference_month=6,
            reference_year=2025,
        )
        superuser = User.objects.create_superuser("admin_csv", "a@b.com", "pass")
        client.force_login(superuser)
        resp = client.get("/admin/finance/transaction/export-csv/")
        assert resp.status_code == 200
        assert "text/csv" in resp["Content-Type"]
        body = resp.content.decode("utf-8")
        assert body.startswith("\ufeff")
        assert "'=CMD" in body

    def test_export_csv_and_reconciliation_denied_without_permission(self, client):
        staff = User.objects.create_user(
            username="staff_csv_denied", password="pass", is_staff=True
        )
        client.force_login(staff)
        assert client.get("/admin/finance/transaction/export-csv/").status_code == 403
        assert (
            client.get("/admin/finance/transaction/reconciliation/").status_code == 403
        )

    def test_reconciliation_lists_and_generates_income_idempotently(
        self, client, adoption, category_income
    ):
        superuser = User.objects.create_superuser("admin_rec", "a@b.com", "pass")
        client.force_login(superuser)

        get_resp = client.get(
            "/admin/finance/transaction/reconciliation/?month=7&year=2025"
        )
        assert get_resp.status_code == 200
        assert get_resp.context["pending_count"] == 1
        assert get_resp.context["paid_count"] == 0

        post_resp = client.post(
            "/admin/finance/transaction/reconciliation/",
            {
                "month": "7",
                "year": "2025",
                "category_id": str(category_income.pk),
                "adoption_ids": [str(adoption.pk)],
            },
        )
        assert post_resp.status_code == 302
        assert (
            Transaction.objects.filter(
                adoption=adoption,
                type=TransactionType.INCOME,
                reference_month=7,
                reference_year=2025,
            ).count()
            == 1
        )

        # Posting again must not duplicate the transaction
        client.post(
            "/admin/finance/transaction/reconciliation/",
            {
                "month": "7",
                "year": "2025",
                "category_id": str(category_income.pk),
                "adoption_ids": [str(adoption.pk)],
            },
        )
        assert (
            Transaction.objects.filter(
                adoption=adoption,
                type=TransactionType.INCOME,
                reference_month=7,
                reference_year=2025,
            ).count()
            == 1
        )

    def test_transaction_admin_initial_data_defaults_to_current_period(self):
        admin = TransactionAdmin(Transaction, AdminSite())
        req = RequestFactory().get("/")
        initial = admin.get_changeform_initial_data(req)
        today = datetime.date.today()
        assert initial["date"] == today
        assert initial["reference_month"] == today.month
        assert initial["reference_year"] == today.year
