import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta

import pytest
from django.db import connection
from django.utils import timezone
from rest_framework.test import APIClient

from factories import AppointmentFactory, DoctorFactory, UserFactory
from scheduling.models import Appointment

THREADS = 10


def next_monday_at(hour):
    today = timezone.localdate()
    day = today + timedelta(days=7 - today.weekday())
    return timezone.make_aware(datetime.combine(day, time(hour)))


def run_in_parallel(calls):
    """Run every callable at the same instant. Returns their results in order."""
    barrier = threading.Barrier(len(calls))

    def worker(call):
        try:
            barrier.wait()
            return call()
        finally:
            connection.close()  # each thread owns its own DB connection

    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        return list(pool.map(worker, calls))


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


@pytest.mark.django_db(transaction=True)
def test_ten_http_requests_for_one_slot_produce_one_201():
    doctor = DoctorFactory()
    patients = UserFactory.create_batch(THREADS, email="")
    start = next_monday_at(9).isoformat()

    def book(patient):
        def call():
            r = client_for(patient).post(
                "/api/appointments/", {"doctor": doctor.id, "start_time": start}, format="json"
            )
            return r.status_code, r.json().get("code")

        return call

    results = run_in_parallel([book(p) for p in patients])

    statuses = [status for status, _ in results]
    assert statuses.count(201) == 1
    assert statuses.count(409) == THREADS - 1
    assert {code for status, code in results if status == 409} == {"slot_unavailable"}
    assert Appointment.objects.filter(doctor=doctor, status="booked").count() == 1


@pytest.mark.django_db(transaction=True)
def test_parallel_cancels_of_one_appointment_succeed_exactly_once():
    patient = UserFactory(email="")
    appt = AppointmentFactory(patient=patient, start_time=next_monday_at(9))

    def cancel():
        return client_for(patient).post(f"/api/appointments/{appt.id}/cancel/").status_code

    statuses = run_in_parallel([cancel] * 5)

    assert statuses.count(200) == 1
    assert statuses.count(409) == 4
    appt.refresh_from_db()
    assert appt.status == "cancelled"