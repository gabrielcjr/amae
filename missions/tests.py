import json
from decimal import Decimal
from unittest.mock import patch

import pytest
from django.db import IntegrityError
from django.test import RequestFactory

from missions.models import (
    Adoption,
    Investor,
    Location,
    MissionField,
    MissionFieldRequest,
)
from missions.views import (
    _serialize_location,
    _serialize_locations,
    _serialize_mission_field,
    missionary_detail,
)

# --- _serialize_location ---


@pytest.mark.django_db
class TestSerializeLocation:
    def test_returns_correct_structure(self, location):
        result = _serialize_location(location)
        assert result == {
            "name": "Vila Teste",
            "lat": float(location.latitude),
            "lng": float(location.longitude),
        }

    def test_coords_are_floats(self, location):
        result = _serialize_location(location)
        assert isinstance(result["lat"], float)
        assert isinstance(result["lng"], float)


# --- _serialize_locations ---


@pytest.mark.django_db
class TestSerializeLocations:
    def test_serializes_all_locations(self, mission_field, location):
        Location.objects.create(
            mission_field=mission_field,
            name="Vila Dois",
            latitude=Decimal("-13.000"),
            longitude=Decimal("-39.000"),
        )
        fields = MissionField.objects.prefetch_related("locations").filter(
            pk=mission_field.pk
        )
        result = _serialize_locations(fields)
        assert len(result) == 2
        names = {loc["name"] for loc in result}
        assert "Vila Teste" in names
        assert "Vila Dois" in names

    def test_empty_fields(self, db):
        result = _serialize_locations([])
        assert result == []


# --- _serialize_mission_field ---


@pytest.mark.django_db
class TestSerializeMissionField:
    def test_returns_correct_structure(self, mission_field, location, missionary):
        missionary.mission_fields.add(mission_field)
        field = MissionField.objects.prefetch_related("locations", "missionaries").get(
            pk=mission_field.pk
        )
        result = _serialize_mission_field(field)
        assert result["id"] == mission_field.pk
        assert result["name"] == "Campo Teste"
        assert result["region"] == "Nordeste"
        assert result["state"] == "BA"
        assert len(result["locations"]) == 1
        assert "João Silva" in result["missionaries"]


# --- Investor.get_display_name ---


@pytest.mark.django_db
class TestInvestorGetDisplayName:
    def test_full_name_when_enabled(self):
        investor = Investor.objects.create(
            name="Maria Santos",
            city="SP",
            state="SP",
            display_full_name=True,
        )
        assert investor.get_display_name() == "Maria Santos"

    def test_masked_name_when_disabled(self):
        investor = Investor.objects.create(
            name="Maria Santos",
            city="SP",
            state="SP",
            display_full_name=False,
        )
        assert investor.get_display_name() == "M...s"

    def test_single_char_name(self):
        investor = Investor.objects.create(
            name="M",
            city="SP",
            state="SP",
            display_full_name=False,
        )
        assert investor.get_display_name() == "M"

    def test_empty_name(self):
        investor = Investor.objects.create(
            name="",
            city="SP",
            state="SP",
            display_full_name=False,
        )
        assert investor.get_display_name() == ""

    def test_two_char_name(self):
        investor = Investor.objects.create(
            name="AB",
            city="SP",
            state="SP",
            display_full_name=False,
        )
        assert investor.get_display_name() == "A...B"


# --- missionary_detail view ---


@pytest.mark.django_db
class TestMissionaryDetailView:
    @pytest.fixture(autouse=True)
    def setup(self):
        self.factory = RequestFactory()

    def _get_context(self, missionary):
        """Call view and capture the context passed to render."""
        request = self.factory.get("/")
        with patch("missions.views.render") as mock_render:
            mock_render.return_value = "ok"
            missionary_detail(request, missionary.pk)
            return mock_render.call_args[0][2]

    def test_locations_have_float_coords(self, missionary, mission_field, location):
        missionary.mission_fields.add(mission_field)
        ctx = self._get_context(missionary)
        locations = ctx["locations"]
        assert len(locations) == 1
        assert isinstance(locations[0]["lat"], float)
        assert isinstance(locations[0]["lng"], float)

    def test_locations_json_is_valid(self, missionary, mission_field, location):
        missionary.mission_fields.add(mission_field)
        ctx = self._get_context(missionary)
        data = json.loads(ctx["locations_json"])
        assert isinstance(data, list)
        assert data[0]["name"] == "Vila Teste"

    def test_no_locations_returns_empty(self, missionary):
        ctx = self._get_context(missionary)
        assert ctx["locations"] == []

    def test_non_public_missionary_returns_404(self, client, missionary):
        missionary.is_public = False
        missionary.save()
        response = client.get(f"/missionaries/{missionary.pk}/")
        assert response.status_code == 404

    def test_non_public_missionary_accessible_by_owner(
        self, client, missionary, django_user_model
    ):
        user = django_user_model.objects.create_user(
            username="owner@test.com", password="pass"
        )
        missionary.user = user
        missionary.is_public = False
        missionary.save()
        client.force_login(user)
        response = client.get(f"/missionaries/{missionary.pk}/")
        assert response.status_code == 200


# --- mission_field_map view ---


@pytest.mark.django_db
class TestMissionFieldMapView:
    def test_fields_json_valid(self, client, mission_field, location, missionary):
        missionary.mission_fields.add(mission_field)
        response = client.get("/mission-fields/")
        data = json.loads(response.context["fields_json"])
        assert isinstance(data, list)
        assert len(data) >= 1

    def test_fields_json_structure(self, client, mission_field, location, missionary):
        missionary.mission_fields.add(mission_field)
        response = client.get("/mission-fields/")
        data = json.loads(response.context["fields_json"])
        field = next(f for f in data if f["id"] == mission_field.pk)
        assert field["name"] == "Campo Teste"
        assert field["region"] == "Nordeste"
        assert field["state"] == "BA"
        assert len(field["locations"]) == 1
        assert isinstance(field["locations"][0]["lat"], float)
        assert "João Silva" in field["missionaries"]


# --- MissionFieldRequest model ---


@pytest.mark.django_db
class TestMissionFieldRequestModel:
    def test_pending_does_not_add_to_m2m(self, missionary, mission_field):
        MissionFieldRequest.objects.create(
            missionary=missionary,
            mission_field=mission_field,
        )
        assert not missionary.mission_fields.filter(pk=mission_field.pk).exists()

    def test_approved_adds_to_m2m(self, missionary, mission_field):
        req = MissionFieldRequest.objects.create(
            missionary=missionary,
            mission_field=mission_field,
        )
        req.status = MissionFieldRequest.Status.APPROVED
        req.save()
        assert missionary.mission_fields.filter(pk=mission_field.pk).exists()

    def test_unique_per_missionary_field_pair(self, missionary, mission_field):
        MissionFieldRequest.objects.create(
            missionary=missionary, mission_field=mission_field
        )
        with pytest.raises(IntegrityError):
            MissionFieldRequest.objects.create(
                missionary=missionary, mission_field=mission_field
            )


# --- Missionary dashboard ---


@pytest.mark.django_db
class TestMissionaryDashboardView:
    def test_unauthenticated_redirects_to_login(self, client):
        response = client.get("/dashboard/missionary/")
        assert response.status_code == 302
        assert "/login/" in response.url

    def test_unlinked_user_sees_unlinked_message(self, client, missionary_user):
        client.force_login(missionary_user)
        response = client.get("/dashboard/missionary/")
        assert response.status_code == 200
        decoded = response.content.decode()
        assert (
            "Profile Not Yet Linked" in decoded
            or "Perfil ainda não vinculado" in decoded
        )

    def test_linked_user_sees_dashboard(self, client, linked_missionary, mission_field):
        linked_missionary.mission_fields.add(mission_field)
        client.force_login(linked_missionary.user)
        response = client.get("/dashboard/missionary/")
        assert response.status_code == 200
        assert response.context["missionary"] == linked_missionary
        assert mission_field in list(response.context["approved_fields"])

    def test_available_excludes_approved_and_pending(
        self, client, linked_missionary, mission_field
    ):
        approved_field = mission_field
        pending_field = MissionField.objects.create(name="Pending Field")
        free_field = MissionField.objects.create(name="Free Field")

        linked_missionary.mission_fields.add(approved_field)
        MissionFieldRequest.objects.create(
            missionary=linked_missionary, mission_field=pending_field
        )

        client.force_login(linked_missionary.user)
        response = client.get("/dashboard/missionary/")
        available = list(response.context["available_fields"])
        assert approved_field not in available
        assert pending_field not in available
        assert free_field in available


@pytest.mark.django_db
class TestRequestMissionField:
    def test_creates_pending_request(self, client, linked_missionary, mission_field):
        client.force_login(linked_missionary.user)
        response = client.post(
            f"/dashboard/missionary/request-field/{mission_field.pk}/",
            {"message": "quero servir"},
        )
        assert response.status_code == 302
        req = MissionFieldRequest.objects.get(
            missionary=linked_missionary, mission_field=mission_field
        )
        assert req.status == MissionFieldRequest.Status.PENDING
        assert req.message == "quero servir"

    def test_duplicate_does_not_create_second(
        self, client, linked_missionary, mission_field
    ):
        MissionFieldRequest.objects.create(
            missionary=linked_missionary, mission_field=mission_field
        )
        client.force_login(linked_missionary.user)
        client.post(f"/dashboard/missionary/request-field/{mission_field.pk}/")
        assert (
            MissionFieldRequest.objects.filter(
                missionary=linked_missionary, mission_field=mission_field
            ).count()
            == 1
        )

    def test_unlinked_user_cannot_create(self, client, missionary_user, mission_field):
        client.force_login(missionary_user)
        client.post(f"/dashboard/missionary/request-field/{mission_field.pk}/")
        assert MissionFieldRequest.objects.count() == 0

    def test_get_not_allowed(self, client, linked_missionary, mission_field):
        client.force_login(linked_missionary.user)
        response = client.get(
            f"/dashboard/missionary/request-field/{mission_field.pk}/"
        )
        assert response.status_code == 405


@pytest.mark.django_db
class TestCancelFieldRequest:
    def test_deletes_own_pending_request(
        self, client, linked_missionary, mission_field
    ):
        req = MissionFieldRequest.objects.create(
            missionary=linked_missionary, mission_field=mission_field
        )
        client.force_login(linked_missionary.user)
        response = client.post(f"/dashboard/missionary/cancel-request/{req.pk}/")
        assert response.status_code == 302
        assert not MissionFieldRequest.objects.filter(pk=req.pk).exists()

    def test_cannot_cancel_approved_request(
        self, client, linked_missionary, mission_field
    ):
        req = MissionFieldRequest.objects.create(
            missionary=linked_missionary,
            mission_field=mission_field,
            status=MissionFieldRequest.Status.APPROVED,
        )
        client.force_login(linked_missionary.user)
        response = client.post(f"/dashboard/missionary/cancel-request/{req.pk}/")
        assert response.status_code == 404
        assert MissionFieldRequest.objects.filter(pk=req.pk).exists()

    def test_cannot_cancel_other_users_request(
        self, client, linked_missionary, mission_field
    ):
        from django.contrib.auth.models import User

        req = MissionFieldRequest.objects.create(
            missionary=linked_missionary, mission_field=mission_field
        )
        intruder = User.objects.create_user(username="intruder@test.com", password="x")
        client.force_login(intruder)
        response = client.post(f"/dashboard/missionary/cancel-request/{req.pk}/")
        assert response.status_code == 302
        assert MissionFieldRequest.objects.filter(pk=req.pk).exists()


# --- Investor dashboard ---


@pytest.mark.django_db
class TestInvestorDashboardView:
    def test_unauthenticated_redirects_to_login(self, client):
        response = client.get("/dashboard/investor/")
        assert response.status_code == 302
        assert "/login/" in response.url

    def test_unlinked_user_sees_unlinked_message(self, client, investor_user):
        client.force_login(investor_user)
        response = client.get("/dashboard/investor/")
        assert response.status_code == 200
        assert response.context["investor"] is None
        decoded = response.content.decode()
        assert (
            "Profile Not Yet Linked" in decoded
            or "Perfil ainda não vinculado" in decoded
        )

    def test_linked_user_dashboard_shows_active_total(
        self, client, linked_investor, missionary, mission_field
    ):
        import datetime as _dt

        Adoption.objects.create(
            investor=linked_investor,
            missionary=missionary,
            mission_field=mission_field,
            monthly_value=Decimal("250.00"),
            start_date=_dt.date(2025, 1, 1),
            status=Adoption.Status.ACTIVE,
        )
        client.force_login(linked_investor.user)
        response = client.get("/dashboard/investor/")
        assert response.status_code == 200
        assert response.context["total_monthly"] == Decimal("250.00")
        assert len(response.context["active_adoptions"]) == 1


@pytest.mark.django_db
class TestRequestAdoption:
    def test_creates_pending_adoption(
        self, client, linked_investor, missionary, mission_field
    ):
        missionary.mission_fields.add(mission_field)
        client.force_login(linked_investor.user)
        response = client.post(
            "/dashboard/investor/request-adoption/",
            {
                "missionary_id": missionary.pk,
                "mission_field_id": mission_field.pk,
                "monthly_value": "100.50",
            },
        )
        assert response.status_code == 302
        adoption = Adoption.objects.get(investor=linked_investor, missionary=missionary)
        assert adoption.status == Adoption.Status.PENDING
        assert adoption.monthly_value == Decimal("100.50")

    def test_rejects_field_not_in_missionary(
        self, client, linked_investor, missionary, mission_field
    ):
        # Don't add field to missionary's mission_fields
        client.force_login(linked_investor.user)
        client.post(
            "/dashboard/investor/request-adoption/",
            {
                "missionary_id": missionary.pk,
                "mission_field_id": mission_field.pk,
                "monthly_value": "100",
            },
        )
        assert (
            Adoption.objects.filter(
                investor=linked_investor, missionary=missionary
            ).count()
            == 0
        )

    def test_rejects_invalid_monthly_value(
        self, client, linked_investor, missionary, mission_field
    ):
        missionary.mission_fields.add(mission_field)
        client.force_login(linked_investor.user)
        client.post(
            "/dashboard/investor/request-adoption/",
            {
                "missionary_id": missionary.pk,
                "mission_field_id": mission_field.pk,
                "monthly_value": "abc",
            },
        )
        assert Adoption.objects.filter(investor=linked_investor).count() == 0

    def test_rejects_non_positive_value(
        self, client, linked_investor, missionary, mission_field
    ):
        missionary.mission_fields.add(mission_field)
        client.force_login(linked_investor.user)
        client.post(
            "/dashboard/investor/request-adoption/",
            {
                "missionary_id": missionary.pk,
                "mission_field_id": mission_field.pk,
                "monthly_value": "0",
            },
        )
        assert Adoption.objects.filter(investor=linked_investor).count() == 0

    def test_rejects_duplicate_pending(
        self, client, linked_investor, missionary, mission_field
    ):
        import datetime as _dt

        missionary.mission_fields.add(mission_field)
        Adoption.objects.create(
            investor=linked_investor,
            missionary=missionary,
            mission_field=mission_field,
            monthly_value=Decimal("100"),
            start_date=_dt.date(2025, 1, 1),
            status=Adoption.Status.PENDING,
        )
        client.force_login(linked_investor.user)
        client.post(
            "/dashboard/investor/request-adoption/",
            {
                "missionary_id": missionary.pk,
                "mission_field_id": mission_field.pk,
                "monthly_value": "200",
            },
        )
        assert (
            Adoption.objects.filter(
                investor=linked_investor,
                missionary=missionary,
                mission_field=mission_field,
            ).count()
            == 1
        )

    def test_unlinked_user_cannot_create(
        self, client, investor_user, missionary, mission_field
    ):
        missionary.mission_fields.add(mission_field)
        client.force_login(investor_user)
        client.post(
            "/dashboard/investor/request-adoption/",
            {
                "missionary_id": missionary.pk,
                "mission_field_id": mission_field.pk,
                "monthly_value": "100",
            },
        )
        assert Adoption.objects.count() == 0


@pytest.mark.django_db
class TestCancelAdoptionRequest:
    def test_deletes_own_pending(
        self, client, linked_investor, missionary, mission_field
    ):
        import datetime as _dt

        adoption = Adoption.objects.create(
            investor=linked_investor,
            missionary=missionary,
            mission_field=mission_field,
            monthly_value=Decimal("100"),
            start_date=_dt.date(2025, 1, 1),
            status=Adoption.Status.PENDING,
        )
        client.force_login(linked_investor.user)
        response = client.post(f"/dashboard/investor/cancel-adoption/{adoption.pk}/")
        assert response.status_code == 302
        assert not Adoption.objects.filter(pk=adoption.pk).exists()

    def test_cannot_cancel_active(
        self, client, linked_investor, missionary, mission_field
    ):
        import datetime as _dt

        adoption = Adoption.objects.create(
            investor=linked_investor,
            missionary=missionary,
            mission_field=mission_field,
            monthly_value=Decimal("100"),
            start_date=_dt.date(2025, 1, 1),
            status=Adoption.Status.ACTIVE,
        )
        client.force_login(linked_investor.user)
        response = client.post(f"/dashboard/investor/cancel-adoption/{adoption.pk}/")
        assert response.status_code == 404
        assert Adoption.objects.filter(pk=adoption.pk).exists()


# --- dashboard_redirect ---


@pytest.mark.django_db
class TestDashboardRedirect:
    def test_missionary_user_goes_to_missionary_dashboard(
        self, client, linked_missionary
    ):
        client.force_login(linked_missionary.user)
        response = client.get("/dashboard/")
        assert response.status_code == 302
        assert response.url == "/dashboard/missionary/"

    def test_investor_user_goes_to_investor_dashboard(self, client, linked_investor):
        client.force_login(linked_investor.user)
        response = client.get("/dashboard/")
        assert response.status_code == 302
        assert response.url == "/dashboard/investor/"

    def test_unlinked_user_goes_to_mission_fields(self, client, missionary_user):
        client.force_login(missionary_user)
        response = client.get("/dashboard/")
        assert response.status_code == 302
        assert response.url == "/mission-fields/"

    def test_unauthenticated_redirects_to_login(self, client):
        response = client.get("/dashboard/")
        assert response.status_code == 302
        assert "/login/" in response.url


# --- MissionField status & reactive calculation tests ---


@pytest.mark.django_db
class TestMissionFieldStatusCalculation:
    def test_initial_creation_calculates_status(self):
        field = MissionField.objects.create(name="Novo Campo", missionaries_needed=1)
        assert field.status == MissionField.Status.UNASSISTED

    def test_initial_creation_needed_zero_is_assisted(self):
        field = MissionField.objects.create(name="Campo Zero", missionaries_needed=0)
        assert field.status == MissionField.Status.ASSISTED

    def test_count_includes_adoption_field_without_m2m(
        self, missionary, investor, mission_field
    ):
        # missionary is NOT added to mission_field.missionaries M2M
        import datetime as _dt

        assert mission_field.get_current_missionaries_count() == 0
        Adoption.objects.create(
            missionary=missionary,
            investor=investor,
            mission_field=mission_field,
            monthly_value=Decimal("500.00"),
            start_date=_dt.date(2025, 1, 1),
            status=Adoption.Status.ACTIVE,
        )
        assert mission_field.get_current_missionaries_count() == 1

    def test_adoption_status_change_updates_mission_field_status(
        self, missionary, investor, mission_field
    ):
        import datetime as _dt

        field = MissionField.objects.create(name="Campo Status", missionaries_needed=1)
        assert field.status == MissionField.Status.UNASSISTED

        adoption = Adoption.objects.create(
            missionary=missionary,
            investor=investor,
            mission_field=field,
            monthly_value=Decimal("500.00"),
            start_date=_dt.date(2025, 1, 1),
            status=Adoption.Status.PENDING,
        )
        field.refresh_from_db()
        assert field.status == MissionField.Status.UNASSISTED

        adoption.status = Adoption.Status.ACTIVE
        adoption.save()
        field.refresh_from_db()
        assert field.status == MissionField.Status.ASSISTED

        adoption.status = Adoption.Status.CANCELLED
        adoption.save()
        field.refresh_from_db()
        assert field.status == MissionField.Status.UNASSISTED

    def test_adoption_delete_updates_mission_field_status(self, missionary, investor):
        import datetime as _dt

        field = MissionField.objects.create(name="Campo Delete", missionaries_needed=1)
        adoption = Adoption.objects.create(
            missionary=missionary,
            investor=investor,
            mission_field=field,
            monthly_value=Decimal("500.00"),
            start_date=_dt.date(2025, 1, 1),
            status=Adoption.Status.ACTIVE,
        )
        field.refresh_from_db()
        assert field.status == MissionField.Status.ASSISTED

        adoption.delete()
        field.refresh_from_db()
        assert field.status == MissionField.Status.UNASSISTED


@pytest.mark.django_db
class TestAdoptionAdminActions:
    def test_approve_adoptions_action_updates_status(self, missionary, investor):
        import datetime as _dt
        from unittest.mock import patch

        from django.contrib.admin.sites import AdminSite

        from missions.admin import AdoptionAdmin

        field = MissionField.objects.create(name="Campo Admin", missionaries_needed=1)
        adoption = Adoption.objects.create(
            missionary=missionary,
            investor=investor,
            mission_field=field,
            monthly_value=Decimal("500.00"),
            start_date=_dt.date(2025, 1, 1),
            status=Adoption.Status.PENDING,
        )

        admin = AdoptionAdmin(Adoption, AdminSite())
        rf = RequestFactory()
        request = rf.get("/")
        with patch.object(admin, "message_user"):
            admin.approve_adoptions(request, Adoption.objects.filter(pk=adoption.pk))

        adoption.refresh_from_db()
        assert adoption.status == Adoption.Status.ACTIVE
        field.refresh_from_db()
        assert field.status == MissionField.Status.ASSISTED


@pytest.mark.django_db
class TestInvestorDetailView:
    def test_unauthenticated_user_sees_masked_name_and_no_contact_info(
        self, client, investor
    ):
        investor.display_full_name = False
        investor.contact_email = "secret@test.com"
        investor.contact_phone = "11999999999"
        investor.save()

        response = client.get(f"/investors/{investor.pk}/")
        assert response.status_code == 200
        content = response.content.decode()
        assert investor.get_display_name() in content
        assert "secret@test.com" not in content
        assert "11999999999" not in content

    def test_owner_user_sees_contact_info(self, client, linked_investor):
        linked_investor.contact_email = "owner@test.com"
        linked_investor.save()

        client.force_login(linked_investor.user)
        response = client.get(f"/investors/{linked_investor.pk}/")
        assert response.status_code == 200
        content = response.content.decode()
        assert "owner@test.com" in content


# --- Business Logic Inconsistency Tests ---


@pytest.mark.django_db
class TestBusinessLogicFixes:
    def test_missionary_counting_excludes_other_fields(
        self, missionary, investor, mission_field
    ):
        import datetime as _dt
        from decimal import Decimal

        missionary.mission_fields.add(mission_field)
        other_field = MissionField.objects.create(name="Other", missionaries_needed=1)

        Adoption.objects.create(
            missionary=missionary,
            investor=investor,
            mission_field=other_field,
            monthly_value=Decimal("100"),
            start_date=_dt.date(2025, 1, 1),
            status=Adoption.Status.ACTIVE,
        )

        assert mission_field.get_current_missionaries_count() == 0
        assert other_field.get_current_missionaries_count() == 1

    def test_general_adoption_updates_all_assigned_fields(
        self, missionary, investor, mission_field
    ):
        import datetime as _dt
        from decimal import Decimal

        missionary.mission_fields.add(mission_field)
        other_field = MissionField.objects.create(name="Other", missionaries_needed=1)
        missionary.mission_fields.add(other_field)

        Adoption.objects.create(
            missionary=missionary,
            investor=investor,
            mission_field=None,
            monthly_value=Decimal("100"),
            start_date=_dt.date(2025, 1, 1),
            status=Adoption.Status.ACTIVE,
        )

        mission_field.refresh_from_db()
        other_field.refresh_from_db()
        assert mission_field.status == MissionField.Status.ASSISTED
        assert other_field.status == MissionField.Status.ASSISTED

    def test_mission_field_request_revert_removes_missionary(
        self, missionary, mission_field
    ):
        from .models import MissionFieldRequest

        req = MissionFieldRequest.objects.create(
            missionary=missionary,
            mission_field=mission_field,
            status=MissionFieldRequest.Status.PENDING,
        )
        req.status = MissionFieldRequest.Status.APPROVED
        req.save()

        assert mission_field in missionary.mission_fields.all()

        req.status = MissionFieldRequest.Status.PENDING
        req.save()

        assert mission_field not in missionary.mission_fields.all()


@pytest.mark.django_db
class TestCriticalSecurityAndIntegrityFixes:
    def test_xss_escaped_in_map_and_missionary_detail(
        self, client, mission_field, missionary
    ):
        payload = "</script><script>alert(1)</script>"
        mission_field.name = f"Campo {payload}"
        mission_field.save()
        Location.objects.create(
            mission_field=mission_field,
            name=f"Vila {payload}",
            latitude=Decimal("-12.971"),
            longitude=Decimal("-38.511"),
        )
        missionary.mission_fields.add(mission_field)

        map_resp = client.get("/mission-fields/")
        assert map_resp.status_code == 200
        assert "</script><script>alert(1)</script>" not in map_resp.content.decode()

        detail_resp = client.get(f"/missionaries/{missionary.pk}/")
        assert detail_resp.status_code == 200
        assert "</script><script>alert(1)</script>" not in detail_resp.content.decode()

    def test_private_missionary_hidden_from_map_investor_detail_and_adoption(
        self, client, mission_field, linked_investor, investor
    ):
        import datetime as _dt

        from missions.models import Missionary

        private_m = Missionary.objects.create(
            name="Missionário Secreto", is_public=False
        )
        private_m.mission_fields.add(mission_field)
        Adoption.objects.create(
            investor=investor,
            missionary=private_m,
            mission_field=mission_field,
            monthly_value=Decimal("200.00"),
            start_date=_dt.date(2025, 1, 1),
            status=Adoption.Status.ACTIVE,
        )

        # Hidden on map HTML & JSON
        map_resp = client.get("/mission-fields/")
        assert "Missionário Secreto" not in map_resp.content.decode()
        data = json.loads(map_resp.context["fields_json"])
        field_entry = next(f for f in data if f["id"] == mission_field.pk)
        assert "Missionário Secreto" not in field_entry["missionaries"]

        # Hidden on public investor_detail
        inv_resp = client.get(f"/investors/{investor.pk}/")
        assert "Missionário Secreto" not in inv_resp.content.decode()

        # Cannot request adoption for private missionary
        client.force_login(linked_investor.user)
        adopt_resp = client.post(
            "/dashboard/investor/request-adoption/",
            {
                "missionary_id": private_m.pk,
                "mission_field_id": mission_field.pk,
                "monthly_value": "100.00",
            },
        )
        assert adopt_resp.status_code == 404

    def test_pending_and_cancelled_adoptions_hidden_from_public_views(
        self, client, missionary, investor, mission_field
    ):
        import datetime as _dt

        Adoption.objects.create(
            investor=investor,
            missionary=missionary,
            mission_field=mission_field,
            monthly_value=Decimal("100.00"),
            start_date=_dt.date(2025, 1, 1),
            status=Adoption.Status.PENDING,
        )
        m_resp = client.get(f"/missionaries/{missionary.pk}/")
        assert list(m_resp.context["adoptions"]) == []

        i_resp = client.get(f"/investors/{investor.pk}/")
        assert list(i_resp.context["adoptions"]) == []

    def test_request_adoption_rejects_nan_infinity_overflow_and_bad_ids(
        self, client, linked_investor, missionary, mission_field
    ):
        missionary.mission_fields.add(mission_field)
        client.force_login(linked_investor.user)

        for bad_value in ("NaN", "Infinity", "999999999999", "10.123"):
            resp = client.post(
                "/dashboard/investor/request-adoption/",
                {
                    "missionary_id": missionary.pk,
                    "mission_field_id": mission_field.pk,
                    "monthly_value": bad_value,
                },
            )
            assert resp.status_code == 302
        assert Adoption.objects.count() == 0

        resp_bad_id = client.post(
            "/dashboard/investor/request-adoption/",
            {
                "missionary_id": "abc",
                "mission_field_id": mission_field.pk,
                "monthly_value": "100.00",
            },
        )
        assert resp_bad_id.status_code == 404

    def test_rejected_field_request_can_be_rerequested(
        self, client, linked_missionary, mission_field
    ):
        from django.utils import timezone

        req = MissionFieldRequest.objects.create(
            missionary=linked_missionary,
            mission_field=mission_field,
            status=MissionFieldRequest.Status.REJECTED,
            reviewed_at=timezone.now(),
        )
        client.force_login(linked_missionary.user)
        resp = client.post(
            f"/dashboard/missionary/request-field/{mission_field.pk}/",
            {"message": "Segunda tentativa"},
        )
        assert resp.status_code == 302
        req.refresh_from_db()
        assert req.status == MissionFieldRequest.Status.PENDING
        assert req.message == "Segunda tentativa"
        assert req.reviewed_at is None
        assert req.reviewed_by is None

    def test_bulk_adoption_delete_and_m2m_changes_recalculate_field_status(
        self, missionary, investor
    ):
        import datetime as _dt

        field = MissionField.objects.create(name="Campo Signal", missionaries_needed=1)
        Adoption.objects.create(
            missionary=missionary,
            investor=investor,
            mission_field=field,
            monthly_value=Decimal("100.00"),
            start_date=_dt.date(2025, 1, 1),
            status=Adoption.Status.ACTIVE,
        )
        field.refresh_from_db()
        assert field.status == MissionField.Status.ASSISTED

        # Bulk queryset delete (does not call Adoption.delete())
        Adoption.objects.filter(mission_field=field).delete()
        field.refresh_from_db()
        assert field.status == MissionField.Status.UNASSISTED

        # General adoption (mission_field=None) + M2M add/remove
        Adoption.objects.create(
            missionary=missionary,
            investor=investor,
            mission_field=None,
            monthly_value=Decimal("100.00"),
            start_date=_dt.date(2025, 1, 1),
            status=Adoption.Status.ACTIVE,
        )
        missionary.mission_fields.add(field)
        field.refresh_from_db()
        assert field.status == MissionField.Status.ASSISTED

        missionary.mission_fields.remove(field)
        field.refresh_from_db()
        assert field.status == MissionField.Status.UNASSISTED

    def test_mission_field_admin_current_missionaries_returns_safe_html(
        self, mission_field
    ):
        from django.contrib.admin.sites import AdminSite
        from django.utils.safestring import SafeString

        from missions.admin import MissionFieldAdmin

        admin = MissionFieldAdmin(MissionField, AdminSite())
        rendered = admin.current_missionaries(mission_field)
        assert isinstance(rendered, SafeString)
        assert "<span" in rendered


@pytest.mark.django_db
class TestFeatureImprovements:
    def test_home_uses_live_database_stats(
        self, client, mission_field, missionary, investor, adoption
    ):
        resp = client.get("/")
        assert resp.status_code == 200
        stats = resp.context["stats"]
        assert stats["mission_fields_count"] == 1
        assert stats["missionaries_count"] == 1
        assert stats["investors_count"] == 1
        assert stats["active_adoptions_count"] == 1

    def test_missionary_list_filters_pagination_and_htmx(
        self, client, mission_field, missionary
    ):
        from missions.models import Missionary

        missionary.mission_fields.add(mission_field)
        Missionary.objects.create(
            name="Ana Souza", city="Recife", state="PE", is_public=True
        )

        resp = client.get("/missionaries/?q=Ana&state=PE")
        assert resp.status_code == 200
        names = [m.name for m in resp.context["missionaries"]]
        assert names == ["Ana Souza"]

        htmx_resp = client.get(
            f"/missionaries/?field={mission_field.pk}", HTTP_HX_REQUEST="true"
        )
        assert htmx_resp.status_code == 200
        content = htmx_resp.content.decode()
        assert "João Silva" in content
        assert "<html" not in content

    def test_mission_field_map_filters_and_detail_page(
        self, client, mission_field, location, missionary
    ):
        MissionField.objects.create(
            name="Campo Sul", state="PR", region="Sul", missionaries_needed=2
        )
        missionary.mission_fields.add(mission_field)

        map_resp = client.get("/mission-fields/?region=Sul")
        assert map_resp.status_code == 200
        field_names = [f.name for f in map_resp.context["mission_fields"]]
        assert field_names == ["Campo Sul"]

        detail_resp = client.get(f"/mission-fields/{mission_field.pk}/")
        assert detail_resp.status_code == 200
        assert mission_field.name in detail_resp.content.decode()
        assert "João Silva" in detail_resp.content.decode()

    def test_missionary_and_investor_profile_edit(
        self, client, linked_missionary, linked_investor
    ):
        client.force_login(linked_missionary.user)
        resp_m = client.post(
            "/dashboard/missionary/profile/",
            {
                "name": "João Atualizado",
                "description": "Nova bio",
                "city": "Feira de Santana",
                "state": "BA",
                "is_public": "on",
            },
        )
        assert resp_m.status_code == 302
        linked_missionary.refresh_from_db()
        assert linked_missionary.name == "João Atualizado"
        assert linked_missionary.city == "Feira de Santana"

        client.force_login(linked_investor.user)
        resp_i = client.post(
            "/dashboard/investor/profile/",
            {
                "name": "Investidor Atualizado",
                "city": "Campinas",
                "state": "SP",
                "contact_email": "novo@inv.com",
                "contact_phone": "11988887777",
            },
        )
        assert resp_i.status_code == 302
        linked_investor.refresh_from_db()
        assert linked_investor.name == "Investidor Atualizado"
        assert linked_investor.display_full_name is False

    def test_field_updates_publish_visibility_and_delete(
        self, client, linked_missionary, linked_investor, mission_field, adoption
    ):
        from missions.models import FieldUpdate

        linked_missionary.mission_fields.add(mission_field)
        client.force_login(linked_missionary.user)
        resp = client.post(
            "/dashboard/missionary/updates/new/",
            {
                "title": "Carta de Dezembro",
                "mission_field": str(mission_field.pk),
                "content": "Deus tem abençoado o campo.",
                "prayer_requests": "Orem pela saúde da equipe.",
            },
        )
        assert resp.status_code == 302
        update = FieldUpdate.objects.get(title="Carta de Dezembro")
        assert update.is_public is False

        # Anonymous user cannot see supporter-only update on detail page
        client.logout()
        anon_resp = client.get(f"/missionaries/{linked_missionary.pk}/")
        assert "Carta de Dezembro" not in anon_resp.content.decode()

        # Supporting investor sees update in investor dashboard
        client.force_login(linked_investor.user)
        inv_resp = client.get("/dashboard/investor/")
        assert "Carta de Dezembro" in inv_resp.content.decode()

        # Missionary can delete own update
        client.force_login(linked_missionary.user)
        del_resp = client.post(f"/dashboard/missionary/updates/{update.pk}/delete/")
        assert del_resp.status_code == 302
        assert not FieldUpdate.objects.filter(pk=update.pk).exists()

    def test_investor_receipt_download_ownership_enforced(
        self, client, linked_investor, income_transaction, expense_transaction
    ):
        client.force_login(linked_investor.user)
        ok_resp = client.get(f"/dashboard/investor/receipt/{income_transaction.pk}/")
        assert ok_resp.status_code == 200
        assert ok_resp["Content-Type"] == "application/pdf"
        assert ok_resp.content[:5] == b"%PDF-"

        # Expense transaction returns 404
        assert (
            client.get(
                f"/dashboard/investor/receipt/{expense_transaction.pk}/"
            ).status_code
            == 404
        )

        # Another investor cannot download someone else's receipt
        from django.contrib.auth.models import User

        other_user = User.objects.create_user(
            username="other_inv@test.com", password="pass"
        )
        Investor.objects.create(user=other_user, name="Outro Investidor")
        client.force_login(other_user)
        assert (
            client.get(
                f"/dashboard/investor/receipt/{income_transaction.pk}/"
            ).status_code
            == 404
        )

    def test_investor_update_and_end_active_adoption(
        self, client, linked_investor, adoption, mission_field, mailoutbox
    ):
        client.force_login(linked_investor.user)
        upd_resp = client.post(
            f"/dashboard/investor/adoption/{adoption.pk}/update/",
            {"monthly_value": "750.00"},
        )
        assert upd_resp.status_code == 302
        adoption.refresh_from_db()
        assert adoption.monthly_value == Decimal("750.00")

        end_resp = client.post(f"/dashboard/investor/adoption/{adoption.pk}/end/")
        assert end_resp.status_code == 302
        adoption.refresh_from_db()
        assert adoption.status == Adoption.Status.CANCELLED
        assert adoption.end_date is not None
        mission_field.refresh_from_db()
        assert mission_field.status == MissionField.Status.UNASSISTED
        assert len(mailoutbox) >= 2


@pytest.mark.django_db
class TestHardeningAndPolish:
    def test_image_sanitization_strips_exif_and_resizes(self):
        import io

        from django.core.exceptions import ValidationError
        from django.core.files.uploadedfile import SimpleUploadedFile
        from PIL import Image

        from amae.images import sanitize_uploaded_image, validate_image_file

        img = Image.new("RGB", (2000, 1000), color="red")
        exif = img.getexif()
        exif[0x010F] = "SecretCameraMake"
        buf = io.BytesIO()
        img.save(buf, format="JPEG", exif=exif)
        uploaded = SimpleUploadedFile(
            "photo.jpg", buf.getvalue(), content_type="image/jpeg"
        )

        cleaned = sanitize_uploaded_image(uploaded)
        with Image.open(cleaned) as result_img:
            assert max(result_img.size) <= 1600
            assert len(result_img.getexif()) == 0

        # Invalid/SVG payload rejected
        svg = SimpleUploadedFile(
            "evil.svg", b"<svg onload=alert(1)></svg>", content_type="image/svg+xml"
        )
        with pytest.raises(ValidationError):
            validate_image_file(svg)

    def test_adoption_clean_and_unique_open_constraint(
        self, missionary, investor, mission_field
    ):
        import datetime as _dt

        from django.core.exceptions import ValidationError

        bad = Adoption(
            missionary=missionary,
            investor=investor,
            mission_field=mission_field,
            monthly_value=Decimal("-10.00"),
            start_date=_dt.date(2025, 5, 1),
            end_date=_dt.date(2025, 4, 1),
        )
        with pytest.raises(ValidationError) as exc_info:
            bad.clean()
        assert "monthly_value" in exc_info.value.error_dict
        assert "end_date" in exc_info.value.error_dict

        Adoption.objects.create(
            missionary=missionary,
            investor=investor,
            mission_field=mission_field,
            monthly_value=Decimal("100.00"),
            start_date=_dt.date(2025, 1, 1),
            status=Adoption.Status.ACTIVE,
        )
        with pytest.raises(IntegrityError):
            Adoption.objects.create(
                missionary=missionary,
                investor=investor,
                mission_field=mission_field,
                monthly_value=Decimal("200.00"),
                start_date=_dt.date(2025, 2, 1),
                status=Adoption.Status.PENDING,
            )

    def test_location_coordinate_bounds_validation(self, mission_field):
        from django.core.exceptions import ValidationError

        loc = Location(
            mission_field=mission_field,
            name="Invalid",
            latitude=Decimal("95.000000"),
            longitude=Decimal("200.000000"),
        )
        with pytest.raises(ValidationError) as exc_info:
            loc.full_clean()
        assert "latitude" in exc_info.value.error_dict
        assert "longitude" in exc_info.value.error_dict

    def test_leaflet_fallback_safe_popup_and_sri(
        self, client, mission_field, location, missionary
    ):
        missionary.mission_fields.add(mission_field)
        detail_resp = client.get(f"/mission-fields/{mission_field.pk}/")
        html = detail_resp.content.decode()
        assert "integrity=" in html
        assert "popupNode.textContent = loc.name" in html

    def test_investor_dashboard_pix_card_and_receipt_pagination(
        self, client, linked_investor, adoption, category_income
    ):
        import datetime as _dt

        from finance.models import Transaction, TransactionType

        for i in range(15):
            Transaction.objects.create(
                type=TransactionType.INCOME,
                category=category_income,
                adoption=adoption,
                description=f"Oferta {i}",
                amount=Decimal("100.00"),
                date=_dt.date(2025, 1, i + 1),
                reference_month=1,
                reference_year=2025,
            )
        client.force_login(linked_investor.user)
        resp1 = client.get("/dashboard/investor/")
        assert resp1.status_code == 200
        assert len(resp1.context["transactions"]) == 12
        assert "org-pix-key" in resp1.content.decode()

        resp2 = client.get("/dashboard/investor/?tx_page=2")
        assert resp2.status_code == 200
        assert len(resp2.context["transactions"]) == 3

    def test_missionary_dashboard_shows_private_notice(self, client, linked_missionary):
        linked_missionary.is_public = False
        linked_missionary.save()
        client.force_login(linked_missionary.user)
        resp = client.get("/dashboard/missionary/")
        assert resp.status_code == 200
        assert "/dashboard/missionary/profile/" in resp.content.decode()
