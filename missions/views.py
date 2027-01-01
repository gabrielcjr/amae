import json
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Prefetch, Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from amae.cache_utils import safe_cache_get_or_set
from amae.notifications import get_admin_notification_emails, send_notification_email
from finance.models import Transaction, TransactionType
from finance.receipt import generate_receipt_pdf
from pages.models import Testimonial

from .forms import FieldUpdateForm, InvestorProfileForm, MissionaryProfileForm
from .models import (
    Adoption,
    BrazilianRegion,
    BrazilianState,
    FieldUpdate,
    Investor,
    Missionary,
    MissionField,
    MissionFieldRequest,
)

MAX_MONTHLY_VALUE = Decimal("99999999.99")


def _serialize_location(location):
    return {
        "name": location.name,
        "lat": float(location.latitude),
        "lng": float(location.longitude),
    }


def _serialize_locations(mission_fields):
    return [
        _serialize_location(location)
        for field in mission_fields
        for location in field.locations.all()
    ]


def _serialize_mission_field(field):
    missionaries = getattr(field, "public_missionaries", None)
    if missionaries is None:
        missionaries = [m for m in field.missionaries.all() if m.is_public]
    return {
        "id": field.pk,
        "name": field.name,
        "description": field.description,
        "region": field.region,
        "state": field.state,
        "status": field.status,
        "missionaries": [m.name for m in missionaries],
        "locations": [
            _serialize_location(location) for location in field.locations.all()
        ],
    }


def _is_email_verified(user):
    verification = getattr(user, "email_verification", None)
    if verification is None:
        return True
    return verification.is_verified


HOME_STATS_CACHE_KEY = "missions:home_stats"


def _compute_home_stats():
    return {
        "mission_fields_count": MissionField.objects.count(),
        "missionaries_count": Missionary.objects.filter(is_public=True).count(),
        "investors_count": Investor.objects.count(),
        "active_adoptions_count": Adoption.objects.filter(
            status=Adoption.Status.ACTIVE
        ).count(),
    }


def home(request):
    stats = safe_cache_get_or_set(HOME_STATS_CACHE_KEY, _compute_home_stats, timeout=60)
    return render(request, "home.html", {"stats": stats})


def missionary_list(request):
    query = request.GET.get("q", "").strip()
    selected_state = request.GET.get("state", "").strip()
    selected_field = request.GET.get("field", "").strip()

    missionaries_qs = Missionary.objects.filter(is_public=True).prefetch_related(
        "mission_fields"
    )
    if query:
        missionaries_qs = missionaries_qs.filter(
            Q(name__icontains=query)
            | Q(city__icontains=query)
            | Q(description__icontains=query)
        )
    if selected_state:
        missionaries_qs = missionaries_qs.filter(state=selected_state)
    if selected_field.isdigit():
        missionaries_qs = missionaries_qs.filter(
            mission_fields__pk=int(selected_field)
        ).distinct()

    paginator = Paginator(missionaries_qs, 12)
    page_obj = paginator.get_page(request.GET.get("page"))

    context = {
        "missionaries": page_obj,
        "page_obj": page_obj,
        "query": query,
        "selected_state": selected_state,
        "selected_field": selected_field,
        "states": BrazilianState.choices,
        "mission_fields": MissionField.objects.order_by("name"),
    }

    if getattr(request, "htmx", False):
        return render(request, "missions/partials/missionary_grid.html", context)
    return render(request, "missions/missionary_list.html", context)


def missionary_detail(request, pk):
    missionary = get_object_or_404(
        Missionary.objects.prefetch_related("mission_fields", "adoptions__investor"),
        pk=pk,
    )
    user = getattr(request, "user", None)
    is_owner_or_staff = bool(
        user
        and user.is_authenticated
        and (user.is_staff or getattr(user, "missionary_profile", None) == missionary)
    )
    if not missionary.is_public and not is_owner_or_staff:
        raise Http404(_("Missionary not found."))

    adoptions_qs = missionary.adoptions.select_related("investor")
    if not is_owner_or_staff:
        adoptions_qs = adoptions_qs.filter(
            status__in=[Adoption.Status.ACTIVE, Adoption.Status.COMPLETED]
        )
    adoptions = adoptions_qs.all()
    fields = missionary.mission_fields.prefetch_related("locations").all()
    locations = _serialize_locations(fields)

    investor_profile = (
        getattr(user, "investor_profile", None)
        if (user and user.is_authenticated)
        else None
    )
    is_supporting_investor = bool(
        investor_profile
        and Adoption.objects.filter(
            investor=investor_profile,
            missionary=missionary,
            status=Adoption.Status.ACTIVE,
        ).exists()
    )
    updates_qs = missionary.updates.select_related("mission_field")
    if not (is_owner_or_staff or is_supporting_investor):
        updates_qs = updates_qs.filter(is_public=True)

    return render(
        request,
        "missions/missionary_detail.html",
        {
            "missionary": missionary,
            "adoptions": adoptions,
            "fields": fields,
            "updates": updates_qs[:10],
            "investor_profile": investor_profile,
            "locations": locations,
            "locations_json": json.dumps(locations),
            "google_maps_api_key": getattr(settings, "GOOGLE_MAPS_API_KEY", ""),
        },
    )


def mission_field_map(request):
    query = request.GET.get("q", "").strip()
    selected_status = request.GET.get("status", "").strip()
    selected_region = request.GET.get("region", "").strip()
    selected_state = request.GET.get("state", "").strip()

    public_missionaries_prefetch = Prefetch(
        "missionaries",
        queryset=Missionary.objects.filter(is_public=True),
        to_attr="public_missionaries",
    )
    mission_fields_qs = MissionField.objects.prefetch_related(
        "locations", public_missionaries_prefetch
    ).all()

    if query:
        mission_fields_qs = mission_fields_qs.filter(
            Q(name__icontains=query) | Q(description__icontains=query)
        )
    if selected_status:
        mission_fields_qs = mission_fields_qs.filter(status=selected_status)
    if selected_region:
        mission_fields_qs = mission_fields_qs.filter(region=selected_region)
    if selected_state:
        mission_fields_qs = mission_fields_qs.filter(state=selected_state)

    mission_fields = list(mission_fields_qs)
    fields_data = [_serialize_mission_field(field) for field in mission_fields]

    return render(
        request,
        "missions/mission_field_map.html",
        {
            "mission_fields": mission_fields,
            "fields_data": fields_data,
            "fields_json": json.dumps(fields_data),
            "query": query,
            "selected_status": selected_status,
            "selected_region": selected_region,
            "selected_state": selected_state,
            "status_choices": MissionField.Status.choices,
            "region_choices": BrazilianRegion.choices,
            "state_choices": BrazilianState.choices,
            "google_maps_api_key": getattr(settings, "GOOGLE_MAPS_API_KEY", ""),
        },
    )


def mission_field_detail(request, pk):
    public_missionaries_prefetch = Prefetch(
        "missionaries",
        queryset=Missionary.objects.filter(is_public=True),
        to_attr="public_missionaries",
    )
    field = get_object_or_404(
        MissionField.objects.prefetch_related(
            "locations", public_missionaries_prefetch
        ),
        pk=pk,
    )
    locations = [_serialize_location(loc) for loc in field.locations.all()]
    current_count = field.get_current_missionaries_count()
    coverage_pct = (
        min(100, int(current_count / field.missionaries_needed * 100))
        if field.missionaries_needed > 0
        else 100
    )
    updates = (
        FieldUpdate.objects.filter(mission_field=field, is_public=True)
        .select_related("missionary")
        .all()[:10]
    )
    testimonials = Testimonial.objects.filter(mission_field=field, is_published=True)

    return render(
        request,
        "missions/mission_field_detail.html",
        {
            "field": field,
            "locations": locations,
            "current_count": current_count,
            "coverage_pct": coverage_pct,
            "updates": updates,
            "testimonials": testimonials,
            "google_maps_api_key": getattr(settings, "GOOGLE_MAPS_API_KEY", ""),
        },
    )


@login_required
def dashboard_redirect(request):
    if getattr(request.user, "missionary_profile", None):
        return redirect("missionary_dashboard")
    if getattr(request.user, "investor_profile", None):
        return redirect("investor_dashboard")
    return redirect("mission_field_map")


@login_required
def missionary_dashboard(request):
    missionary = getattr(request.user, "missionary_profile", None)

    if missionary is None:
        return render(
            request,
            "missions/missionary_dashboard.html",
            {"missionary": None},
        )

    approved_fields = list(
        missionary.mission_fields.prefetch_related("locations").all()
    )
    requests_qs = missionary.field_requests.select_related("mission_field").all()
    pending_requests = [
        r for r in requests_qs if r.status == MissionFieldRequest.Status.PENDING
    ]
    rejected_requests = [
        r for r in requests_qs if r.status == MissionFieldRequest.Status.REJECTED
    ]

    taken_field_ids = {f.pk for f in approved_fields}
    taken_field_ids.update(r.mission_field_id for r in pending_requests)

    available_fields = (
        MissionField.objects.exclude(pk__in=taken_field_ids)
        .prefetch_related("locations")
        .order_by("name")
    )

    active_supporters = list(
        missionary.adoptions.filter(status=Adoption.Status.ACTIVE)
        .select_related("investor", "mission_field")
        .order_by("-start_date")
    )
    total_monthly_support = sum(
        (a.monthly_value for a in active_supporters), Decimal("0")
    )
    updates = list(missionary.updates.select_related("mission_field").all()[:10])
    update_form = FieldUpdateForm(missionary=missionary)

    return render(
        request,
        "missions/missionary_dashboard.html",
        {
            "missionary": missionary,
            "approved_fields": approved_fields,
            "pending_requests": pending_requests,
            "rejected_requests": rejected_requests,
            "available_fields": available_fields,
            "active_supporters": active_supporters,
            "total_monthly_support": total_monthly_support,
            "updates": updates,
            "update_form": update_form,
            "email_verified": _is_email_verified(request.user),
        },
    )


@login_required
def missionary_profile_edit(request):
    missionary = getattr(request.user, "missionary_profile", None)
    if missionary is None:
        messages.error(request, _("Your missionary profile has not been linked yet."))
        return redirect("missionary_dashboard")

    if request.method == "POST":
        form = MissionaryProfileForm(request.POST, request.FILES, instance=missionary)
        if form.is_valid():
            form.save()
            messages.success(request, _("Profile updated successfully."))
            return redirect("missionary_dashboard")
    else:
        form = MissionaryProfileForm(instance=missionary)

    return render(
        request,
        "missions/missionary_profile_edit.html",
        {"form": form, "missionary": missionary},
    )


@login_required
@require_POST
def create_field_update(request):
    missionary = getattr(request.user, "missionary_profile", None)
    if missionary is None:
        messages.error(request, _("Your missionary profile has not been linked yet."))
        return redirect("missionary_dashboard")

    form = FieldUpdateForm(request.POST, request.FILES, missionary=missionary)
    if form.is_valid():
        update = form.save(commit=False)
        update.missionary = missionary
        update.save()
        messages.success(request, _("Field update published successfully."))
    else:
        messages.error(
            request, _("Could not publish update. Please check the form fields.")
        )
    return redirect("missionary_dashboard")


@login_required
@require_POST
def delete_field_update(request, update_id):
    missionary = getattr(request.user, "missionary_profile", None)
    if missionary is None:
        return redirect("missionary_dashboard")

    update = get_object_or_404(FieldUpdate, pk=update_id, missionary=missionary)
    update.delete()
    messages.success(request, _("Field update deleted."))
    return redirect("missionary_dashboard")


@login_required
@require_POST
def request_mission_field(request, field_id):
    missionary = getattr(request.user, "missionary_profile", None)
    if missionary is None:
        messages.error(request, _("Your missionary profile has not been linked yet."))
        return redirect("missionary_dashboard")

    field = get_object_or_404(MissionField, pk=field_id)
    message_text = request.POST.get("message", "").strip()

    field_req, created = MissionFieldRequest.objects.get_or_create(
        missionary=missionary,
        mission_field=field,
        defaults={"message": message_text},
    )

    reopened = False
    if created:
        messages.success(
            request,
            _('Request sent for field "%(field_name)s". Awaiting approval.')
            % {"field_name": field.name},
        )
    elif (
        field_req.status == MissionFieldRequest.Status.REJECTED
        and not missionary.mission_fields.filter(pk=field.pk).exists()
    ):
        field_req.status = MissionFieldRequest.Status.PENDING
        field_req.message = message_text
        field_req.reviewed_at = None
        field_req.reviewed_by = None
        field_req.created_at = timezone.now()
        field_req.save()
        reopened = True
        messages.success(
            request,
            _('Request sent for field "%(field_name)s". Awaiting approval.')
            % {"field_name": field.name},
        )
    else:
        messages.info(request, _("You have already requested this field."))

    if created or reopened:
        send_notification_email(
            subject=_("New mission field request - AMAE"),
            message=_(
                'Missionary "%(missionary)s" requested to serve in "%(field)s".\n\nMessage: %(message)s'
            )
            % {
                "missionary": missionary.name,
                "field": field.name,
                "message": message_text or "-",
            },
            recipient_list=get_admin_notification_emails(),
        )

    return redirect("missionary_dashboard")


@login_required
@require_POST
def cancel_field_request(request, request_id):
    missionary = getattr(request.user, "missionary_profile", None)
    if missionary is None:
        return redirect("missionary_dashboard")

    field_request = get_object_or_404(
        MissionFieldRequest,
        pk=request_id,
        missionary=missionary,
        status=MissionFieldRequest.Status.PENDING,
    )
    field_name = field_request.mission_field.name
    field_request.delete()
    messages.success(
        request,
        _('Request for "%(field_name)s" cancelled.') % {"field_name": field_name},
    )
    return redirect("missionary_dashboard")


def investor_detail(request, pk):
    investor = get_object_or_404(Investor, pk=pk)
    user = getattr(request, "user", None)
    can_view_contact_info = bool(
        user
        and user.is_authenticated
        and (user.is_staff or getattr(user, "investor_profile", None) == investor)
    )
    adoptions_qs = investor.adoptions.select_related("missionary")
    if not can_view_contact_info:
        adoptions_qs = adoptions_qs.filter(
            status__in=[Adoption.Status.ACTIVE, Adoption.Status.COMPLETED],
            missionary__is_public=True,
        )
    adoptions = adoptions_qs.all()
    return render(
        request,
        "missions/investor_detail.html",
        {
            "investor": investor,
            "adoptions": adoptions,
            "can_view_contact_info": can_view_contact_info,
        },
    )


@login_required
def investor_dashboard(request):
    investor = getattr(request.user, "investor_profile", None)

    if investor is None:
        return render(
            request,
            "missions/investor_dashboard.html",
            {"investor": None},
        )

    adoptions = list(
        investor.adoptions.select_related("missionary", "mission_field").order_by(
            "-start_date"
        )
    )
    active_adoptions = [a for a in adoptions if a.status == Adoption.Status.ACTIVE]
    pending_adoptions = [a for a in adoptions if a.status == Adoption.Status.PENDING]
    closed_adoptions = [
        a
        for a in adoptions
        if a.status in (Adoption.Status.COMPLETED, Adoption.Status.CANCELLED)
    ]

    total_monthly = sum((a.monthly_value for a in active_adoptions), Decimal("0"))

    available_missionaries = (
        Missionary.objects.filter(is_public=True, mission_fields__isnull=False)
        .distinct()
        .prefetch_related("mission_fields")
        .order_by("name")
    )

    transactions_qs = (
        Transaction.objects.filter(
            adoption__investor=investor, type=TransactionType.INCOME
        )
        .select_related("adoption__missionary", "adoption__mission_field", "category")
        .order_by("-date", "-created_at")
    )
    transactions_page = Paginator(transactions_qs, 12).get_page(
        request.GET.get("tx_page")
    )

    active_missionary_ids = {a.missionary_id for a in active_adoptions}
    field_updates = (
        FieldUpdate.objects.filter(missionary_id__in=active_missionary_ids)
        .select_related("missionary", "mission_field")
        .order_by("-created_at")[:10]
        if active_missionary_ids
        else []
    )

    return render(
        request,
        "missions/investor_dashboard.html",
        {
            "investor": investor,
            "active_adoptions": active_adoptions,
            "pending_adoptions": pending_adoptions,
            "closed_adoptions": closed_adoptions,
            "total_monthly": total_monthly,
            "available_missionaries": available_missionaries,
            "transactions": transactions_page,
            "transactions_page": transactions_page,
            "field_updates": field_updates,
            "email_verified": _is_email_verified(request.user),
        },
    )


@login_required
def investor_profile_edit(request):
    investor = getattr(request.user, "investor_profile", None)
    if investor is None:
        messages.error(request, _("Your investor profile has not been linked yet."))
        return redirect("investor_dashboard")

    if request.method == "POST":
        form = InvestorProfileForm(request.POST, instance=investor)
        if form.is_valid():
            form.save()
            messages.success(request, _("Profile updated successfully."))
            return redirect("investor_dashboard")
    else:
        form = InvestorProfileForm(instance=investor)

    return render(
        request,
        "missions/investor_profile_edit.html",
        {"form": form, "investor": investor},
    )


@login_required
def investor_receipt_pdf(request, tx_id):
    investor = getattr(request.user, "investor_profile", None)
    if investor is None:
        raise Http404(_("Receipt not found."))

    tx = get_object_or_404(
        Transaction.objects.select_related("adoption__investor"),
        pk=tx_id,
        type=TransactionType.INCOME,
        adoption__investor=investor,
    )
    pdf = generate_receipt_pdf(tx)
    response = HttpResponse(pdf, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="recibo_{tx.pk}.pdf"'
    return response


def _parse_monthly_value(raw_value):
    try:
        value = Decimal(raw_value.replace(",", "."))
    except (InvalidOperation, AttributeError):
        return None
    if not value.is_finite():
        return None
    if value > MAX_MONTHLY_VALUE:
        return None
    if value != value.quantize(Decimal("0.01")):
        return None
    return value


def _parse_positive_int(raw_value):
    try:
        value = int(raw_value)
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def _has_open_adoption(investor, missionary, field):
    return Adoption.objects.filter(
        investor=investor,
        missionary=missionary,
        mission_field=field,
        status__in=[Adoption.Status.PENDING, Adoption.Status.ACTIVE],
    ).exists()


@login_required
@require_POST
def request_adoption(request):
    investor = getattr(request.user, "investor_profile", None)
    if investor is None:
        messages.error(request, _("Your investor profile has not been linked yet."))
        return redirect("investor_dashboard")

    missionary_id = _parse_positive_int(request.POST.get("missionary_id"))
    field_id = _parse_positive_int(request.POST.get("mission_field_id"))
    if missionary_id is None or field_id is None:
        raise Http404(_("Invalid missionary or field."))

    missionary = get_object_or_404(Missionary, pk=missionary_id, is_public=True)
    field = get_object_or_404(MissionField, pk=field_id)

    if not missionary.mission_fields.filter(pk=field.pk).exists():
        messages.error(
            request, _("Mission field does not belong to the selected missionary.")
        )
        return redirect("investor_dashboard")

    monthly_value = _parse_monthly_value(request.POST.get("monthly_value", "").strip())
    if monthly_value is None:
        messages.error(request, _("Invalid monthly amount."))
        return redirect("investor_dashboard")
    if monthly_value <= 0:
        messages.error(request, _("Monthly amount must be greater than zero."))
        return redirect("investor_dashboard")

    try:
        with transaction.atomic():
            if _has_open_adoption(investor, missionary, field):
                messages.info(
                    request,
                    _(
                        "You already have an active or pending adoption for this missionary in this field."
                    ),
                )
                return redirect("investor_dashboard")

            Adoption.objects.create(
                investor=investor,
                missionary=missionary,
                mission_field=field,
                monthly_value=monthly_value,
                start_date=timezone.now().date(),
                status=Adoption.Status.PENDING,
            )
    except IntegrityError:
        messages.info(
            request,
            _(
                "You already have an active or pending adoption for this missionary in this field."
            ),
        )
        return redirect("investor_dashboard")

    send_notification_email(
        subject=_("New adoption request - AMAE"),
        message=_(
            'Investor "%(investor)s" requested adoption of "%(missionary)s" '
            'in field "%(field)s" (R$ %(value)s/month).'
        )
        % {
            "investor": investor.name,
            "missionary": missionary.name,
            "field": field.name,
            "value": monthly_value,
        },
        recipient_list=get_admin_notification_emails(),
    )
    messages.success(
        request,
        _('Adoption request sent for "%(missionary_name)s". Awaiting approval.')
        % {"missionary_name": missionary.name},
    )
    return redirect("investor_dashboard")


@login_required
@require_POST
def update_adoption(request, adoption_id):
    investor = getattr(request.user, "investor_profile", None)
    if investor is None:
        return redirect("investor_dashboard")

    adoption = get_object_or_404(
        Adoption,
        pk=adoption_id,
        investor=investor,
        status__in=[Adoption.Status.ACTIVE, Adoption.Status.PENDING],
    )
    monthly_value = _parse_monthly_value(request.POST.get("monthly_value", "").strip())
    if monthly_value is None or monthly_value <= 0:
        messages.error(request, _("Invalid monthly amount."))
        return redirect("investor_dashboard")

    old_value = adoption.monthly_value
    adoption.monthly_value = monthly_value
    adoption.save(update_fields=["monthly_value", "updated_at"])

    send_notification_email(
        subject=_("Adoption monthly amount updated - AMAE"),
        message=_(
            'Investor "%(investor)s" updated monthly support for "%(missionary)s" '
            "from R$ %(old)s to R$ %(new)s."
        )
        % {
            "investor": investor.name,
            "missionary": adoption.missionary.name,
            "old": old_value,
            "new": monthly_value,
        },
        recipient_list=get_admin_notification_emails(),
    )
    messages.success(request, _("Monthly amount updated successfully."))
    return redirect("investor_dashboard")


@login_required
@require_POST
def end_adoption(request, adoption_id):
    investor = getattr(request.user, "investor_profile", None)
    if investor is None:
        return redirect("investor_dashboard")

    adoption = get_object_or_404(
        Adoption,
        pk=adoption_id,
        investor=investor,
        status=Adoption.Status.ACTIVE,
    )
    adoption.status = Adoption.Status.CANCELLED
    adoption.end_date = timezone.now().date()
    adoption.save()

    send_notification_email(
        subject=_("Active adoption ended by investor - AMAE"),
        message=_(
            'Investor "%(investor)s" ended the active adoption for "%(missionary)s".'
        )
        % {
            "investor": investor.name,
            "missionary": adoption.missionary.name,
        },
        recipient_list=get_admin_notification_emails(),
    )
    messages.success(
        request,
        _('Adoption for "%(missionary_name)s" has been ended.')
        % {"missionary_name": adoption.missionary.name},
    )
    return redirect("investor_dashboard")


@login_required
@require_POST
def cancel_adoption_request(request, adoption_id):
    investor = getattr(request.user, "investor_profile", None)
    if investor is None:
        return redirect("investor_dashboard")

    adoption = get_object_or_404(
        Adoption,
        pk=adoption_id,
        investor=investor,
        status=Adoption.Status.PENDING,
    )
    missionary_name = adoption.missionary.name
    adoption.delete()
    messages.success(
        request,
        _('Adoption request for "%(missionary_name)s" cancelled.')
        % {"missionary_name": missionary_name},
    )
    return redirect("investor_dashboard")
