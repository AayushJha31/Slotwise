from datetime import date, datetime, time

import pytest
from django.db import IntegrityError, transaction
from django.utils import timezone

from scheduling.models import Appointment
from scheduling.services.booking import (
    DuplicateBooking,
    InvalidSlot,
    InvalidState,
    NotFound,
    SlotUnavailable,
    book_appointment,
    cancel_appointment,
    reschedule_appointment,
)

MONDAY = date(2030, 1, 7)
NOW = timezone.make_aware(datetime(2030, 1, 1, 8))


def aware(h, m=0):
    return timezone.make_aware(datetime.combine(MONDAY, time(h, m)))


def book(doctor, patient, start):
    return book_appointment(doctor_id=doctor.id, patient=patient, start_time=start, now=NOW)


def test_book_success(doctor, patient):
    appt = book(doctor, patient, aware(9))
    assert appt.status == "booked"
    assert appt.end_time == aware(9, 30)


def test_taken_slot_is_a_conflict(doctor, patient, other_patient):
    book(doctor, patient, aware(9))
    with pytest.raises(SlotUnavailable):
        book(doctor, other_patient, aware(9))


def test_time_off_the_slot_grid_is_rejected(doctor, patient):
    with pytest.raises(InvalidSlot):
        book(doctor, patient, aware(9, 10))


def test_past_time_is_rejected(doctor, patient):
    with pytest.raises(InvalidSlot):
        book_appointment(doctor_id=doctor.id, patient=patient, start_time=aware(9), now=aware(10))


def test_one_active_booking_per_doctor(doctor, patient):
    book(doctor, patient, aware(9))
    with pytest.raises(DuplicateBooking):
        book(doctor, patient, aware(10))


def test_cancelled_slot_can_be_rebooked(doctor, patient, other_patient):
    appt = book(doctor, patient, aware(9))
    cancel_appointment(appointment_id=appt.id, user=patient, now=NOW)
    assert book(doctor, other_patient, aware(9)).status == "booked"


def test_other_patient_cannot_cancel(doctor, patient, other_patient):
    appt = book(doctor, patient, aware(9))
    with pytest.raises(NotFound):
        cancel_appointment(appointment_id=appt.id, user=other_patient, now=NOW)
    appt.refresh_from_db()
    assert appt.status == "booked"


def test_receptionist_can_cancel_any_appointment(doctor, patient, receptionist):
    appt = book(doctor, patient, aware(9))
    cancel_appointment(appointment_id=appt.id, user=receptionist, now=NOW)
    appt.refresh_from_db()
    assert appt.status == "cancelled"


def test_cannot_cancel_twice(doctor, patient):
    appt = book(doctor, patient, aware(9))
    cancel_appointment(appointment_id=appt.id, user=patient, now=NOW)
    with pytest.raises(InvalidState):
        cancel_appointment(appointment_id=appt.id, user=patient, now=NOW)


def test_reschedule_moves_the_appointment(doctor, patient):
    appt = book(doctor, patient, aware(9))
    new = reschedule_appointment(
        appointment_id=appt.id, user=patient, new_start_time=aware(10), now=NOW
    )
    appt.refresh_from_db()
    assert appt.status == "cancelled"
    assert new.status == "booked" and new.start_time == aware(10)


def test_failed_reschedule_keeps_the_original_booking(doctor, patient, other_patient):
    mine = book(doctor, patient, aware(9))
    book(doctor, other_patient, aware(10))
    with pytest.raises(SlotUnavailable):
        reschedule_appointment(
            appointment_id=mine.id, user=patient, new_start_time=aware(10), now=NOW
        )
    mine.refresh_from_db()
    assert mine.status == "booked"  # the cancel was rolled back


def test_database_constraint_blocks_duplicates_even_without_the_service(doctor, patient, other_patient):
    book(doctor, patient, aware(9))
    with pytest.raises(IntegrityError), transaction.atomic():
        Appointment.objects.create(
            doctor=doctor, patient=other_patient, start_time=aware(9), end_time=aware(9, 30)
        )