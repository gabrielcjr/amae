from django.contrib import admin, messages
from django.utils import timezone
from django.utils.html import format_html
from django.utils.translation import gettext as _

from amae.notifications import send_notification_email

from .models import (
    Adoption,
    FieldUpdate,
    Investor,
    Location,
    Missionary,
    MissionField,
    MissionFieldRequest,
)


class LocationInline(admin.TabularInline):
    model = Location
    extra = 1
    min_num = 1
    validate_min = True


@admin.register(MissionField)
class MissionFieldAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "country",
        "region",
        "state",
        "missionaries_needed",
        "current_missionaries",
        "status",
        "created_at",
    )
    search_fields = ("name",)
    list_filter = ("country", "state", "region", "status")
    readonly_fields = ("status",)
    inlines = [LocationInline]

    @admin.display(description="Missionários Atuais")
    def current_missionaries(self, obj):
        current = obj.get_current_missionaries_count()
        needed = obj.missionaries_needed
        percentage = (current / needed * 100) if needed > 0 else 0
        color = "green" if current >= needed else "orange" if current > 0 else "red"
        return format_html(
            '<span style="color: {}; font-weight: bold;">{}/{} ({}%)</span>',
            color,
            current,
            needed,
            f"{percentage:.0f}",
        )

    class Media:
        js = ("js/mission_field_country.js",)


@admin.register(Missionary)
class MissionaryAdmin(admin.ModelAdmin):
    list_display = ("name", "user", "city", "state", "is_public", "created_at")
    search_fields = ("name", "city", "user__username", "user__email")
    list_filter = ("state", "is_public")
    filter_horizontal = ("mission_fields",)
    autocomplete_fields = ("user",)


@admin.register(Investor)
class InvestorAdmin(admin.ModelAdmin):
    list_display = ("name", "user", "city", "state", "display_full_name", "created_at")
    search_fields = ("name", "city", "user__username", "user__email")
    list_filter = ("state", "display_full_name")
    autocomplete_fields = ("user",)


@admin.register(MissionFieldRequest)
class MissionFieldRequestAdmin(admin.ModelAdmin):
    list_display = (
        "missionary",
        "mission_field",
        "status",
        "created_at",
        "reviewed_at",
        "reviewed_by",
    )
    list_filter = ("status", "mission_field")
    search_fields = ("missionary__name", "mission_field__name")
    autocomplete_fields = ("missionary", "mission_field", "reviewed_by")
    readonly_fields = ("created_at", "reviewed_at", "reviewed_by")
    actions = ("approve_requests", "reject_requests")

    @admin.action(description="Aprovar solicitações selecionadas")
    def approve_requests(self, request, queryset):
        # Save per-row (not bulk update) so MissionFieldRequest.save() runs
        # and adds the mission field to the missionary's M2M.
        pending = queryset.filter(
            status=MissionFieldRequest.Status.PENDING
        ).select_related("missionary__user", "mission_field")
        count = 0
        for req in pending:
            req.status = MissionFieldRequest.Status.APPROVED
            req.reviewed_at = timezone.now()
            req.reviewed_by = request.user
            req.save()
            count += 1
            if req.missionary.user and req.missionary.user.email:
                send_notification_email(
                    subject=_("Field request approved - AMAE"),
                    message=_(
                        'Hello %(name)s,\n\nYour request to serve in "%(field)s" has been approved!'
                    )
                    % {
                        "name": req.missionary.name,
                        "field": req.mission_field.name,
                    },
                    recipient_list=[req.missionary.user.email],
                )
        self.message_user(
            request, f"{count} solicitação(ões) aprovada(s).", messages.SUCCESS
        )

    @admin.action(description="Rejeitar solicitações selecionadas")
    def reject_requests(self, request, queryset):
        pending = list(
            queryset.filter(status=MissionFieldRequest.Status.PENDING).select_related(
                "missionary__user", "mission_field"
            )
        )
        now = timezone.now()
        count = queryset.filter(status=MissionFieldRequest.Status.PENDING).update(
            status=MissionFieldRequest.Status.REJECTED,
            reviewed_at=now,
            reviewed_by=request.user,
        )
        for req in pending:
            if req.missionary.user and req.missionary.user.email:
                send_notification_email(
                    subject=_("Field request update - AMAE"),
                    message=_(
                        'Hello %(name)s,\n\nYour request for field "%(field)s" was not approved at this time.'
                    )
                    % {
                        "name": req.missionary.name,
                        "field": req.mission_field.name,
                    },
                    recipient_list=[req.missionary.user.email],
                )
        self.message_user(
            request, f"{count} solicitação(ões) rejeitada(s).", messages.SUCCESS
        )


@admin.register(Adoption)
class AdoptionAdmin(admin.ModelAdmin):
    list_display = (
        "investor",
        "missionary",
        "mission_field",
        "monthly_value",
        "status",
        "start_date",
        "end_date",
    )
    list_filter = ("status", "mission_field")
    search_fields = ("investor__name", "missionary__name")
    autocomplete_fields = ("investor", "missionary", "mission_field")
    actions = ("approve_adoptions", "reject_adoptions")

    @admin.action(description="Aprovar adoções selecionadas")
    def approve_adoptions(self, request, queryset):
        pending = queryset.filter(status=Adoption.Status.PENDING).select_related(
            "investor__user", "missionary__user", "mission_field"
        )
        count = 0
        for adoption in pending:
            adoption.status = Adoption.Status.ACTIVE
            adoption.save()
            count += 1
            investor_email = adoption.investor.contact_email or (
                adoption.investor.user.email if adoption.investor.user else ""
            )
            if investor_email:
                send_notification_email(
                    subject=_("Adoption approved - AMAE"),
                    message=_(
                        'Hello %(investor)s,\n\nYour adoption of missionary "%(missionary)s" (R$ %(value)s/month) has been approved and is now active!'
                    )
                    % {
                        "investor": adoption.investor.name,
                        "missionary": adoption.missionary.name,
                        "value": adoption.monthly_value,
                    },
                    recipient_list=[investor_email],
                )
            if adoption.missionary.user and adoption.missionary.user.email:
                send_notification_email(
                    subject=_("New active adoption - AMAE"),
                    message=_(
                        "Hello %(missionary)s,\n\nA new adoption supporting your ministry (%(investor)s) is now active!"
                    )
                    % {
                        "missionary": adoption.missionary.name,
                        "investor": adoption.investor.get_display_name(),
                    },
                    recipient_list=[adoption.missionary.user.email],
                )
        self.message_user(
            request, f"{count} adoção(ões) aprovada(s).", messages.SUCCESS
        )

    @admin.action(description="Rejeitar adoções selecionadas")
    def reject_adoptions(self, request, queryset):
        pending = queryset.filter(status=Adoption.Status.PENDING).select_related(
            "investor__user", "missionary"
        )
        count = 0
        for adoption in pending:
            adoption.status = Adoption.Status.CANCELLED
            adoption.save()
            count += 1
            investor_email = adoption.investor.contact_email or (
                adoption.investor.user.email if adoption.investor.user else ""
            )
            if investor_email:
                send_notification_email(
                    subject=_("Adoption request update - AMAE"),
                    message=_(
                        'Hello %(investor)s,\n\nYour adoption request for "%(missionary)s" was cancelled by administration.'
                    )
                    % {
                        "investor": adoption.investor.name,
                        "missionary": adoption.missionary.name,
                    },
                    recipient_list=[investor_email],
                )
        self.message_user(
            request, f"{count} adoção(ões) rejeitada(s).", messages.SUCCESS
        )


@admin.register(FieldUpdate)
class FieldUpdateAdmin(admin.ModelAdmin):
    list_display = ("title", "missionary", "mission_field", "is_public", "created_at")
    list_filter = ("is_public", "mission_field")
    search_fields = ("title", "content", "missionary__name")
    autocomplete_fields = ("missionary", "mission_field")
