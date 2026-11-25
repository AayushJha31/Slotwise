from datetime import datetime, time, timedelta

from django.utils import timezone
from rest_framework.test import APIClient


def next_monday_at(h):
    today = timezone.localdate()
    day = today + timedelta(days=7 - today.weekday())  # always 1-7 days ahead
    return timezone.make_aware(datetime.combine(day, time(h)))


def test_booking_api_status_codes(doctor, patient, other_patient):
    payload = {"doctor": doctor.id, "start_time": next_monday_at(9).isoformat()}
    client = APIClient()

    client.force_authenticate(patient)
    assert client.post("/api/appointments/", payload, format="json").status_code == 201

    client.force_authenticate(other_patient)
    r = client.post("/api/appointments/", payload, format="json")
    assert r.status_code == 409
    assert r.json()["code"] == "slot_unavailable"

    past = {**payload, "start_time": "2020-01-01T09:00:00+05:30"}
    assert client.post("/api/appointments/", past, format="json").status_code == 400


def test_booking_requires_login(db):
    r = APIClient().post("/api/appointments/", {}, format="json")
    assert r.status_code in (401, 403)