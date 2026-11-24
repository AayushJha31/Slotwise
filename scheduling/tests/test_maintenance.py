from datetime import date, datetime, time, timedelta

import pytest
from django.utils import timezone

from scheduling.services.booking import book_appointment, mark_completed
from scheduling.services.maintenance import flag_stale_appointments

MONDAY = date(2030, 1, 7)
NOW = timezone.make_aware(datetime(2030, 1, 1, 8))


def aware(h, m=0):
    return timezone.make_aware(datetime.combine(MONDAY, time(h, m)))


@pytest.fixture
def appt(doctor, patient):
    return book_appointment(doctor_id=doctor.id, patient=patient, start_time=aware(9), now=NOW)  # ends 9:30


def test_flags_unclosed_appointments_after_the_grace_period(appt):
    assert flag_stale_appointments(now=aware(9, 30) + timedelta(minutes=61)) == 1
    appt.refresh_from_db()
    assert appt.needs_review and appt.status == "booked"


def test_does_not_flag_inside_the_grace_period(appt):
    assert flag_stale_appointments(now=aware(10)) == 0


def test_does_not_flag_appointments_with_an_outcome(doctor, appt):
    mark_completed(appointment_id=appt.id, user=doctor.user, now=aware(10))
    assert flag_stale_appointments(now=aware(12)) == 0


def test_flagging_is_idempotent(appt):
    later = aware(12)
    assert flag_stale_appointments(now=later) == 1
    assert flag_stale_appointments(now=later) == 0