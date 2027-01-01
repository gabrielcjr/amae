from decimal import Decimal

from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _

from amae.cache_utils import safe_cache_get_or_set
from amae.notifications import get_admin_notification_emails, send_notification_email
from finance.models import Transaction, TransactionType
from finance.receipt import format_brl
from missions.models import Adoption, Investor, Missionary, MissionField

from .forms import ContactForm
from .models import FAQ, Page, Testimonial

TRANSPARENCY_STATS_CACHE_KEY = "pages:transparency_stats"


def _compute_transparency_stats():
    totals = Transaction.objects.aggregate(
        total_income=Sum("amount", filter=Q(type=TransactionType.INCOME)),
        total_expense=Sum("amount", filter=Q(type=TransactionType.EXPENSE)),
    )
    total_income = totals["total_income"] or Decimal("0")
    total_expense = totals["total_expense"] or Decimal("0")

    expense_by_category = [
        {
            "name": row["category__name"],
            "total": format_brl(row["total"] or Decimal("0")),
        }
        for row in (
            Transaction.objects.filter(type=TransactionType.EXPENSE)
            .values("category__name")
            .annotate(total=Sum("amount"))
            .order_by("-total")
        )
    ]

    status_counts = {
        row["status"]: row["count"]
        for row in MissionField.objects.values("status").annotate(count=Count("id"))
    }
    fields_total = sum(status_counts.values())

    return {
        "fields_total": fields_total,
        "fields_assisted": status_counts.get(MissionField.Status.ASSISTED, 0),
        "fields_partially": status_counts.get(
            MissionField.Status.PARTIALLY_ASSISTED, 0
        ),
        "fields_unassisted": status_counts.get(MissionField.Status.UNASSISTED, 0),
        "missionaries_count": Missionary.objects.filter(is_public=True).count(),
        "investors_count": Investor.objects.count(),
        "active_adoptions_count": Adoption.objects.filter(
            status=Adoption.Status.ACTIVE
        ).count(),
        "total_income": format_brl(total_income),
        "total_expense": format_brl(total_expense),
        "balance": format_brl(total_income - total_expense),
        "expense_by_category": expense_by_category,
    }


def _build_transparency_stats():
    return safe_cache_get_or_set(
        TRANSPARENCY_STATS_CACHE_KEY, _compute_transparency_stats, timeout=300
    )


def page_detail(request, slug):
    page = get_object_or_404(Page, slug=slug, is_published=True)
    context = {"page": page}
    if slug == "transparencia":
        context["transparency_stats"] = _build_transparency_stats()
    return render(request, "pages/page_detail.html", context)


def faq(request):
    faqs = FAQ.objects.filter(is_published=True)
    return render(request, "pages/faq.html", {"faqs": faqs})


def contact(request):
    success = request.GET.get("sent") == "1"
    if request.method == "POST":
        form = ContactForm(request.POST)
        if form.is_valid():
            if not form.is_spam():
                contact_msg = form.save()
                send_notification_email(
                    subject=_("New contact message: %(subject)s")
                    % {"subject": contact_msg.subject},
                    message=_(
                        "From: %(name)s <%(email)s>\n\nSubject: %(subject)s\n\n%(message)s"
                    )
                    % {
                        "name": contact_msg.name,
                        "email": contact_msg.email,
                        "subject": contact_msg.subject,
                        "message": contact_msg.message,
                    },
                    recipient_list=get_admin_notification_emails(),
                )
            return redirect(f"{reverse('contact')}?sent=1")
    else:
        form = ContactForm()
    return render(request, "pages/contact.html", {"form": form, "success": success})


def testimonials(request):
    testimonials_list = Testimonial.objects.filter(is_published=True).select_related(
        "mission_field"
    )
    return render(
        request, "pages/testimonials.html", {"testimonials": testimonials_list}
    )
