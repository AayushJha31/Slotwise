from datetime import date, datetime, time, timedelta

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from scheduling.models import Appointment, Doctor
from scheduling.services.booking import (
    InvalidState,
    NotFound,
    book_appointment,
    cancel_appointment,
    mark_arrived,
)

User = get_user_model()

MONDAY = date(2030, 1, 7)
NOW = timezone.make_aware(datetime(2030, 1, 1, 8))


def aware(h, m=0):
    return timezone.make_aware(datetime.combine(MONDAY, time(h, m)))


@pytest.fixture
def appt(doctor, patient):
    return book_appointment(doctor_id=doctor.id, patient=patient, start_time=aware(9), now=NOW)


# ---------- arrival rules (service level) ----------

def test_receptionist_marks_arrival(appt, receptionist):
    done = mark_arrived(appointment_id=appt.id, user=receptionist, now=aware(8, 45))
    assert done.arrived_at == aware(8, 45)


def test_arrival_is_only_allowed_on_the_day(appt, receptionist):
    with pytest.raises(InvalidState):
        mark_arrived(appointment_id=appt.id, user=receptionist, now=aware(9) - timedelta(days=1))


def test_cannot_arrive_twice(appt, receptionist):
    mark_arrived(appointment_id=appt.id, user=receptionist, now=aware(8, 45))
    with pytest.raises(InvalidState):
        mark_arrived(appointment_id=appt.id, user=receptionist, now=aware(8, 50))


def test_cancelled_appointment_cannot_arrive(appt, patient, receptionist):
    cancel_appointment(appointment_id=appt.id, user=patient, now=NOW)
    with pytest.raises(InvalidState):
        mark_arrived(appointment_id=appt.id, user=receptionist, now=aware(8, 45))


def test_patient_cannot_mark_arrival(appt, patient):
    with pytest.raises(NotFound):
        mark_arrived(appointment_id=appt.id, user=patient, now=aware(8, 45))


# ---------- daily schedule API (uses the real "today") ----------

def make_today(doctor, patient, hour, **extra):
    start = timezone.make_aware(datetime.combine(timezone.localdate(), time(hour)))
    return Appointment.objects.create(
        doctor=doctor, patient=patient, start_time=start, end_time=start + timedelta(minutes=30), **extra
    )


def api(user=None):
    client = APIClient()
    if user:
        client.force_authenticate(user)
    return client


def test_schedule_is_ordered_by_time_and_hides_cancelled(doctor, patient, other_patient, receptionist):
    make_today(doctor, patient, 11)
    make_today(doctor, other_patient, 9)
    make_today(doctor, patient, 10, status="cancelled")

    data = api(receptionist).get("/api/schedule/today/").json()
    hours = [a["start_time"][11:13] for a in data["appointments"]]
    assert hours == ["09", "11"]


def test_queue_follows_arrival_order_not_appointment_order(doctor, patient, other_patient, receptionist):
    early_slot = make_today(doctor, patient, 9, arrived_at=timezone.now())
    late_slot = make_today(doctor, other_patient, 11, arrived_at=timezone.now() - timedelta(minutes=10))

    queue = api(receptionist).get("/api/schedule/today/").json()["queue"]
    assert [(q["position"], q["appointment"]) for q in queue] == [(1, late_slot.id), (2, early_slot.id)]


def test_doctor_sees_only_their_own_day(doctor, patient, receptionist):
    other_user = User.objects.create_user("drjones", password="x", role="doctor")
    other_doc = Doctor.objects.create(user=other_user, specialization="ENT")
    make_today(doctor, patient, 9)
    make_today(other_doc, patient, 10)

    assert len(api(doctor.user).get("/api/schedule/today/").json()["appointments"]) == 1
    assert len(api(receptionist).get("/api/schedule/today/").json()["appointments"]) == 2
    only_ent = api(receptionist).get(f"/api/schedule/today/?doctor={other_doc.id}").json()
    assert len(only_ent["appointments"]) == 1


def test_patients_and_anonymous_users_cannot_see_the_schedule(patient):
    assert api(patient).get("/api/schedule/today/").status_code == 403
    assert api().get("/api/schedule/today/").status_code == 401


def test_arrive_endpoint_permissions(doctor, patient, receptionist):
    appt = make_today(doctor, patient, 9)
    assert api(patient).post(f"/api/appointments/{appt.id}/arrive/").status_code == 403
    assert api(doctor.user).post(f"/api/appointments/{appt.id}/arrive/").status_code == 403

    r = api(receptionist).post(f"/api/appointments/{appt.id}/arrive/")
    assert r.status_code == 200 and r.json()["arrived_at"] is not None
    assert api(receptionist).post(f"/api/appointments/{appt.id}/arrive/").status_code == 409