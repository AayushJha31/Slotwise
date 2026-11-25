from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from rest_framework.test import APIClient

from factories import DoctorFactory


def api(user=None):
    client = APIClient()
    if user:
        client.force_authenticate(user)
    return client


def next_monday():
    today = timezone.localdate()
    return today + timedelta(days=7 - today.weekday())


def slots_url(doctor_id):
    return f"/api/doctors/{doctor_id}/slots/"


def test_lists_slots_for_a_working_day(doctor, patient):
    r = api(patient).get(slots_url(doctor.id), {"date": next_monday().isoformat()})
    assert r.status_code == 200
    assert r.json()["slot_minutes"] == 30
    assert len(r.json()["slots"]) == 4


def test_missing_date_is_rejected(doctor, patient):
    assert api(patient).get(slots_url(doctor.id)).status_code == 400


def test_past_date_is_rejected(doctor, patient):
    yesterday = (timezone.localdate() - timedelta(days=1)).isoformat()
    assert api(patient).get(slots_url(doctor.id), {"date": yesterday}).status_code == 400


def test_date_too_far_ahead_is_rejected(doctor, patient):
    far = timezone.localdate() + timedelta(days=settings.SLOTWISE_MAX_DAYS_AHEAD + 1)
    assert api(patient).get(slots_url(doctor.id), {"date": far.isoformat()}).status_code == 400


def test_unknown_doctor_returns_404(patient):
    r = api(patient).get(slots_url(99999), {"date": next_monday().isoformat()})
    assert r.status_code == 404


def test_doctor_list_filters_by_specialization(patient, doctor):
    DoctorFactory(user__username="drent", specialization="ENT")
    r = api(patient).get("/api/doctors/", {"specialization": "ent"})  # case-insensitive
    assert [d["specialization"] for d in r.json()] == ["ENT"]