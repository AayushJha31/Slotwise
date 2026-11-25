import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time

import pytest
from django.contrib.auth import get_user_model
from django.db import connection
from django.utils import timezone

from scheduling.models import Appointment, Doctor, WorkingHours
from scheduling.services.booking import BookingError, book_appointment

User = get_user_model()

MONDAY = date(2030, 1, 7)
NOW = timezone.make_aware(datetime(2030, 1, 1, 8))
THREADS = 10


def aware(h, m=0):
    return timezone.make_aware(datetime.combine(MONDAY, time(h, m)))


@pytest.fixture
def doctor(transactional_db):
    user = User.objects.create_user("drsmith", password="x", role="doctor")
    doc = Doctor.objects.create(user=user, specialization="General", slot_minutes=30)
    WorkingHours.objects.create(doctor=doc, weekday=0, start_time=time(9), end_time=time(11))
    return doc


@pytest.fixture
def patients(transactional_db):
    return [User.objects.create_user(f"p{i}", password="x") for i in range(THREADS)]


def run_concurrently(tasks):
    """Run all tasks at the same instant; return 'ok' or the error code for each."""
    barrier = threading.Barrier(len(tasks))

    def worker(task):
        try:
            barrier.wait()  # release every thread together
            task()
            return "ok"
        except BookingError as exc:
            return exc.code
        finally:
            connection.close()  # each thread opens its own DB connection

    with ThreadPoolExecutor(max_workers=len(tasks)) as pool:
        return list(pool.map(worker, tasks))


def attempt(doctor, patient, start):
    return lambda: book_appointment(doctor_id=doctor.id, patient=patient, start_time=start, now=NOW)


@pytest.mark.django_db(transaction=True)
def test_ten_people_one_slot_exactly_one_wins(doctor, patients):
    results = run_concurrently([attempt(doctor, p, aware(9)) for p in patients])

    assert results.count("ok") == 1
    assert results.count("slot_unavailable") == THREADS - 1
    assert Appointment.objects.filter(doctor=doctor, start_time=aware(9), status="booked").count() == 1


@pytest.mark.django_db(transaction=True)
def test_same_patient_cannot_double_book_in_parallel(doctor, patients):
    # No DB constraint covers this rule, so only the row lock protects it.
    slots = [aware(9), aware(9, 30), aware(10), aware(10, 30)]
    results = run_concurrently([attempt(doctor, patients[0], s) for s in slots])

    assert results.count("ok") == 1
    assert results.count("duplicate_booking") == len(slots) - 1


@pytest.mark.django_db(transaction=True)
def test_different_slots_all_succeed(doctor, patients):
    slots = [aware(9), aware(9, 30), aware(10), aware(10, 30)]
    results = run_concurrently([attempt(doctor, p, s) for p, s in zip(patients, slots, strict=False)])

    assert results == ["ok"] * len(slots)  # the lock doesn't wrongly reject valid bookings