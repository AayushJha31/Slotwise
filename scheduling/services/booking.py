from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone

from accounts.models import User
from scheduling.models import Appointment, Doctor

from .slots import get_available_slots

from notifications.dispatch import enqueue_notification

# ---------- Domain errors (each knows its HTTP status) ----------

class BookingError(Exception):
    status_code = 400
    code = "booking_error"


class InvalidSlot(BookingError):
    status_code = 400
    code = "invalid_slot"


class SlotUnavailable(BookingError):
    status_code = 409
    code = "slot_unavailable"


class DuplicateBooking(BookingError):
    status_code = 409
    code = "duplicate_booking"


class InvalidState(BookingError):
    status_code = 409
    code = "invalid_state"


class NotFound(BookingError):
    status_code = 404
    code = "not_found"


# ---------- Booking ----------

def book_appointment(*, doctor_id, patient, start_time, now=None) -> Appointment:
    now = now or timezone.now()

    with transaction.atomic():
        # Layer 1: lock this doctor's row. Concurrent bookings for the same
        # doctor wait here, then re-check availability one at a time.
        try:
            doctor = Doctor.objects.select_for_update().get(pk=doctor_id)
        except Doctor.DoesNotExist:
            raise InvalidSlot("Doctor not found.")

        _assert_slot_bookable(doctor, start_time, now)
        _assert_no_active_booking(doctor, patient, now)

        try:
            # Savepoint, so an IntegrityError doesn't poison the outer transaction.
            with transaction.atomic():
                appt = Appointment.objects.create(
                    doctor=doctor,
                    patient=patient,
                    start_time=start_time,
                    end_time=start_time + timedelta(minutes=doctor.slot_minutes),
                )
        except IntegrityError:
            # Layer 2 fired: the DB constraint caught a duplicate we somehow missed.
            raise SlotUnavailable("That slot was just taken.")

        enqueue_notification(appt.id, "confirmation")  # runs only if the whole transaction commits
        return appt


def _assert_slot_bookable(doctor, start_time, now):
    day = timezone.localtime(start_time).date()
    if start_time in set(get_available_slots(doctor, day, now=now)):
        return
    # Not available. Tell "someone else has it" (409) from "never valid" (400).
    if Appointment.objects.filter(
        doctor=doctor, start_time=start_time, status=Appointment.Status.BOOKED
    ).exists():
        raise SlotUnavailable("This slot has already been booked.")
    raise InvalidSlot("That is not a valid bookable time for this doctor.")


def _assert_no_active_booking(doctor, patient, now):
    # Business rule FR-14. No DB constraint covers this one, so the lock is what protects it.
    if Appointment.objects.filter(
        doctor=doctor, patient=patient, status=Appointment.Status.BOOKED, start_time__gt=now
    ).exists():
        raise DuplicateBooking("You already have an upcoming appointment with this doctor.")


# ---------- Cancel and reschedule ----------

def cancel_appointment(*, appointment_id, user, now=None, notify=True) -> Appointment:
    now = now or timezone.now()

    with transaction.atomic():
        try:
            appt = Appointment.objects.select_for_update().get(pk=appointment_id)
        except Appointment.DoesNotExist:
            raise NotFound("Appointment not found.")

        if not _can_manage(user, appt):
            raise NotFound("Appointment not found.")  # 404, not 403: don't reveal it exists

        if appt.status != Appointment.Status.BOOKED:
            raise InvalidState(f"Appointment is already {appt.status}.")
        if appt.start_time <= now:
            raise InvalidState("Past appointments cannot be cancelled.")

        appt.status = Appointment.Status.CANCELLED
        appt.save(update_fields=["status"])
        if notify:
            enqueue_notification(appt.id, "cancellation")
        return appt


def reschedule_appointment(*, appointment_id, user, new_start_time, now=None) -> Appointment:
    """Atomic cancel + rebook. If the new slot fails, the original stays booked."""
    with transaction.atomic():
        old = cancel_appointment(appointment_id=appointment_id, user=user, now=now, notify=False)
        if old.start_time == new_start_time:
            raise InvalidSlot("The new time is the same as the current one.")
        return book_appointment(
            doctor_id=old.doctor_id, patient=old.patient, start_time=new_start_time, now=now
        )
  

def _can_manage(user, appt) -> bool:
    return user.is_superuser or user.role == User.Role.RECEPTIONIST or appt.patient_id == user.id

# ---------- Recording outcomes (doctor / receptionist) ----------

def mark_completed(*, appointment_id, user, now=None) -> Appointment:
    return _record_outcome(appointment_id, user, Appointment.Status.COMPLETED, now)


def mark_no_show(*, appointment_id, user, now=None) -> Appointment:
    return _record_outcome(appointment_id, user, Appointment.Status.NO_SHOW, now)


def _record_outcome(appointment_id, user, new_status, now):
    now = now or timezone.now()

    with transaction.atomic():
        try:
            appt = Appointment.objects.select_for_update().get(pk=appointment_id)
        except Appointment.DoesNotExist:
            raise NotFound("Appointment not found.")

        if not _can_record_outcome(user, appt):
            raise NotFound("Appointment not found.")
        if appt.status != Appointment.Status.BOOKED:
            raise InvalidState(f"Appointment is already {appt.status}.")
        if appt.start_time > now:
            raise InvalidState("An outcome can't be recorded before the appointment starts.")

        appt.status = new_status
        appt.needs_review = False
        appt.save(update_fields=["status", "needs_review"])
        return appt


def _can_record_outcome(user, appt) -> bool:
    # Receptionists: any appointment. Doctors: only their own.
    return (
        user.is_superuser
        or user.role == User.Role.RECEPTIONIST
        or appt.doctor.user_id == user.id
    )

def mark_arrived(*, appointment_id, user, now=None) -> Appointment:
    now = now or timezone.now()

    with transaction.atomic():
        try:
            appt = Appointment.objects.select_for_update().get(pk=appointment_id)
        except Appointment.DoesNotExist:
            raise NotFound("Appointment not found.")

        if not (user.is_superuser or user.role == User.Role.RECEPTIONIST):
            raise NotFound("Appointment not found.")
        if appt.status != Appointment.Status.BOOKED:
            raise InvalidState(f"Appointment is {appt.status}.")
        if timezone.localtime(appt.start_time).date() != timezone.localtime(now).date():
            raise InvalidState("Arrival can only be recorded on the day of the appointment.")
        if appt.arrived_at:
            raise InvalidState("Patient is already marked as arrived.")

        appt.arrived_at = now
        appt.save(update_fields=["arrived_at"])
        return appt