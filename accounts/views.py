import json

from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.signing import BadSignature, SignatureExpired, TimestampSigner
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from amae.notifications import EMAIL_VERIFICATION_SALT, send_verification_email
from finance.models import Transaction, TransactionType

from .forms import InvestorRegisterForm, MissionaryRegisterForm
from .models import EmailVerification


def register_investor(request):
    if request.user.is_authenticated:
        return redirect("dashboard_redirect")
    if request.method == "POST":
        form = InvestorRegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            EmailVerification.objects.get_or_create(user=user)
            send_verification_email(request, user)
            login(request, user)
            return redirect("dashboard_redirect")
    else:
        form = InvestorRegisterForm()
    return render(request, "accounts/register_investor.html", {"form": form})


def register_missionary(request):
    if request.user.is_authenticated:
        return redirect("dashboard_redirect")
    if request.method == "POST":
        form = MissionaryRegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            EmailVerification.objects.get_or_create(user=user)
            send_verification_email(request, user)
            login(request, user)
            return redirect("dashboard_redirect")
    else:
        form = MissionaryRegisterForm()
    return render(request, "accounts/register_missionary.html", {"form": form})


def verify_email(request, token):
    signer = TimestampSigner(salt=EMAIL_VERIFICATION_SALT)
    try:
        value = signer.unsign(token, max_age=60 * 60 * 48)
        user_pk_str, email = value.split(":", 1)
        user = User.objects.get(pk=int(user_pk_str), email__iexact=email)
    except (BadSignature, SignatureExpired, ValueError, User.DoesNotExist):
        messages.error(
            request,
            _("This verification link is invalid or has expired."),
        )
        return redirect(
            "dashboard_redirect" if request.user.is_authenticated else "login"
        )

    verification, _created = EmailVerification.objects.get_or_create(user=user)
    if not verification.is_verified:
        verification.is_verified = True
        verification.verified_at = timezone.now()
        verification.save(update_fields=["is_verified", "verified_at"])

    messages.success(request, _("Your email address has been verified!"))
    return redirect("dashboard_redirect" if request.user.is_authenticated else "login")


@login_required
@require_POST
def resend_verification(request):
    verification, _created = EmailVerification.objects.get_or_create(user=request.user)
    if verification.is_verified:
        messages.info(request, _("Your email address is already verified."))
    else:
        send_verification_email(request, request.user)
        messages.success(
            request,
            _("A new verification link has been sent to your email address."),
        )
    return redirect("dashboard_redirect")


@login_required
def export_my_data(request):
    """LGPD data portability export for the authenticated user."""
    user = request.user
    payload = {
        "exported_at": timezone.now().isoformat(),
        "account": {
            "username": user.username,
            "email": user.email,
            "first_name": user.first_name,
            "last_name": user.last_name,
            "date_joined": user.date_joined.isoformat(),
        },
    }

    missionary = getattr(user, "missionary_profile", None)
    if missionary is not None:
        payload["missionary_profile"] = {
            "name": missionary.name,
            "description": missionary.description,
            "city": missionary.city,
            "state": missionary.state,
            "is_public": missionary.is_public,
            "mission_fields": list(
                missionary.mission_fields.values_list("name", flat=True)
            ),
            "field_requests": [
                {
                    "field": req.mission_field.name,
                    "status": req.status,
                    "message": req.message,
                    "created_at": req.created_at.isoformat(),
                }
                for req in missionary.field_requests.select_related("mission_field")
            ],
            "field_updates": [
                {
                    "title": upd.title,
                    "content": upd.content,
                    "prayer_requests": upd.prayer_requests,
                    "is_public": upd.is_public,
                    "created_at": upd.created_at.isoformat(),
                }
                for upd in missionary.updates.all()
            ],
        }

    investor = getattr(user, "investor_profile", None)
    if investor is not None:
        payload["investor_profile"] = {
            "name": investor.name,
            "city": investor.city,
            "state": investor.state,
            "contact_email": investor.contact_email,
            "contact_phone": investor.contact_phone,
            "display_full_name": investor.display_full_name,
            "adoptions": [
                {
                    "missionary": a.missionary.name,
                    "mission_field": a.mission_field.name if a.mission_field else None,
                    "monthly_value": str(a.monthly_value),
                    "status": a.status,
                    "start_date": a.start_date.isoformat(),
                    "end_date": a.end_date.isoformat() if a.end_date else None,
                }
                for a in investor.adoptions.select_related(
                    "missionary", "mission_field"
                )
            ],
            "contributions": [
                {
                    "date": tx.date.isoformat(),
                    "description": tx.description,
                    "amount": str(tx.amount),
                    "reference": f"{tx.reference_month:02d}/{tx.reference_year}",
                }
                for tx in Transaction.objects.filter(
                    adoption__investor=investor, type=TransactionType.INCOME
                ).order_by("-date")
            ],
        }

    response = HttpResponse(
        json.dumps(payload, indent=2, ensure_ascii=False),
        content_type="application/json; charset=utf-8",
    )
    response["Content-Disposition"] = 'attachment; filename="amae_my_data.json"'
    return response


@login_required
def delete_account(request):
    """LGPD self-service account deletion with password confirmation."""
    if request.method == "POST":
        password = request.POST.get("password", "")
        if not request.user.check_password(password):
            messages.error(request, _("Incorrect password. Account was not deleted."))
            return render(request, "accounts/delete_account.html")

        user = request.user
        with transaction.atomic():
            missionary = getattr(user, "missionary_profile", None)
            if missionary is not None:
                missionary.is_public = False
                missionary.user = None
                missionary.save(update_fields=["is_public", "user", "updated_at"])

            investor = getattr(user, "investor_profile", None)
            if investor is not None:
                investor.contact_email = ""
                investor.contact_phone = ""
                investor.display_full_name = False
                investor.user = None
                investor.save(
                    update_fields=[
                        "contact_email",
                        "contact_phone",
                        "display_full_name",
                        "user",
                        "updated_at",
                    ]
                )

            logout(request)
            user.delete()

        messages.success(request, _("Your account has been permanently deleted."))
        return redirect("home")

    return render(request, "accounts/delete_account.html")
