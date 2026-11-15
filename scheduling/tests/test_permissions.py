from datetime import datetime, time, timedelta

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from scheduling.models import Appointment, Doctor, WorkingHours

User = get_user_model()


def api(user=None):
    client = APIClient()
    if user:
        client.force_authenticate(user)
    return client


def next_monday_at(h):
    today = timezone.localdate()
    day = today + timedelta(days=7 - today.weekday())
    return timezone.make_aware(datetime.combine(day, time(h)))


def payload(doctor, hour=9, **extra):
    return {"doctor": doctor.id, "start_time": next_monday_at(hour).isoformat(), **extra}


def test_anonymous_cannot_list_doctors(db):
    assert api().get("/api/doctors/").status_code == 401


def test_patient_can_list_doctors(patient, doctor):
    r = api(patient).get("/api/doctors/")
    assert r.status_code == 200 and len(r.json()) == 1


def test_doctor_cannot_book_appointments(doctor):
    r = api(doctor.user).post("/api/appointments/", payload(doctor), format="json")
    assert r.status_code == 403


def test_receptionist_must_name_a_patient(doctor, receptionist):
    r = api(receptionist).post("/api/appointments/", payload(doctor), format="json")
    assert r.status_code == 400


def test_receptionist_books_on_behalf_of_a_patient(doctor, receptionist, patient):
    r = api(receptionist).post("/api/appointments/", payload(doctor, patient=patient.id), format="json")
    assert r.status_code == 201
    assert r.json()["patient"] == patient.id


def test_patient_cannot_book_for_someone_else(doctor, patient, other_patient):
    r = api(patient).post("/api/appointments/", payload(doctor, patient=other_patient.id), format="json")
    assert r.status_code == 201
    assert r.json()["patient"] == patient.id  # the extra field was ignored


def test_each_role_sees_only_its_own_appointments(doctor, patient, other_patient, receptionist):
    other_user = User.objects.create_user("drjones", password="x", role="doctor")
    other_doc = Doctor.objects.create(user=other_user, specialization="ENT", slot_minutes=30)
    WorkingHours.objects.create(doctor=other_doc, weekday=0, start_time=time(9), end_time=time(11))

    api(patient).post("/api/appointments/", payload(doctor), format="json")
    api(other_patient).post("/api/appointments/", payload(other_doc), format="json")

    assert len(api(patient).get("/api/appointments/").json()) == 1
    assert len(api(doctor.user).get("/api/appointments/").json()) == 1
    assert len(api(other_user).get("/api/appointments/").json()) == 1
    assert len(api(receptionist).get("/api/appointments/").json()) == 2


def test_patient_cannot_use_outcome_endpoints(doctor, patient):
    appt = api(patient).post("/api/appointments/", payload(doctor), format="json").json()
    assert api(patient).post(f"/api/appointments/{appt['id']}/complete/").status_code == 403
    assert api(patient).post(f"/api/appointments/{appt['id']}/no-show/").status_code == 403


def test_doctor_cannot_cancel_via_patient_endpoint(doctor, patient):
    appt = api(patient).post("/api/appointments/", payload(doctor), format="json").json()
    assert api(doctor.user).post(f"/api/appointments/{appt['id']}/cancel/").status_code == 403