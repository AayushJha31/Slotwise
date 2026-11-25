from datetime import date, datetime, time

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone

from scheduling.models import Doctor
from scheduling.services.booking import (
    InvalidState,
    NotFound,
    book_appointment,
    mark_completed,
    mark_no_show,
)

User = get_user_model()

MONDAY = date(2030, 1, 7)
NOW = timezone.make_aware(datetime(2030, 1, 1, 8))


def aware(h, m=0):
    return timezone.make_aware(datetime.combine(MONDAY, time(h, m)))


@pytest.fixture
def appt(doctor, patient):
    return book_appointment(doctor_id=doctor.id, patient=patient, start_time=aware(9), now=NOW)


def test_doctor_completes_after_start_time(doctor, appt):
    done = mark_completed(appointment_id=appt.id, user=doctor.user, now=aware(10))
    assert done.status == "completed"


def test_cannot_record_outcome_before_start(doctor, appt):
    with pytest.raises(InvalidState):
        mark_completed(appointment_id=appt.id, user=doctor.user, now=NOW)


def test_another_doctor_cannot_record_outcome(appt):
    stranger = User.objects.create_user("drjones", password="x", role="doctor")
    Doctor.objects.create(user=stranger, specialization="ENT")
    with pytest.raises(NotFound):
        mark_completed(appointment_id=appt.id, user=stranger, now=aware(10))


def test_receptionist_can_mark_no_show(receptionist, appt):
    done = mark_no_show(appointment_id=appt.id, user=receptionist, now=aware(10))
    assert done.status == "no_show"


def test_outcome_cannot_be_changed_once_recorded(doctor, appt):
    mark_completed(appointment_id=appt.id, user=doctor.user, now=aware(10))
    with pytest.raises(InvalidState):
        mark_no_show(appointment_id=appt.id, user=doctor.user, now=aware(10))