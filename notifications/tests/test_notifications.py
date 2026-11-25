from datetime import date, datetime, time, timedelta
from unittest.mock import patch

import pytest
from django.core import mail
from django.utils import timezone

from notifications.models import NotificationLog
from notifications.services import find_due_reminders, send_notification
from scheduling.services.booking import (
    SlotUnavailable,
    book_appointment,
    cancel_appointment,
    reschedule_appointment,
)

MONDAY = date(2030, 1, 7)
NOW = timezone.make_aware(datetime(2030, 1, 1, 8))


def aware(h, m=0):
    return timezone.make_aware(datetime.combine(MONDAY, time(h, m)))


@pytest.fixture
def appt(doctor, patient):
    return book_appointment(doctor_id=doctor.id, patient=patient, start_time=aware(9), now=NOW)


def subjects():
    return [m.subject for m in mail.outbox]


# ---------- sending ----------

def test_confirmation_is_sent_and_logged(appt):
    assert send_notification(appt.id, "confirmation", now=NOW) == "sent"
    assert mail.outbox[0].to == ["pat@example.com"]
    assert NotificationLog.objects.filter(appointment=appt, kind="confirmation").count() == 1


def test_running_twice_sends_only_one_message(appt):
    assert send_notification(appt.id, "confirmation", now=NOW) == "sent"
    assert send_notification(appt.id, "confirmation", now=NOW) == "duplicate"
    assert len(mail.outbox) == 1


def test_failed_send_leaves_no_log_so_a_retry_can_succeed(appt):
    with patch("notifications.services.send_mail", side_effect=OSError("smtp down")):
        with pytest.raises(OSError):
            send_notification(appt.id, "confirmation", now=NOW)
    assert NotificationLog.objects.count() == 0
    assert send_notification(appt.id, "confirmation", now=NOW) == "sent"


def test_reminder_is_skipped_for_a_cancelled_appointment(appt, patient):
    cancel_appointment(appointment_id=appt.id, user=patient, now=NOW)
    assert send_notification(appt.id, "reminder_2h", now=NOW) == "skipped"
    assert mail.outbox == []


def test_cancellation_notice_only_goes_out_for_cancelled_appointments(appt, patient):
    assert send_notification(appt.id, "cancellation", now=NOW) == "skipped"
    cancel_appointment(appointment_id=appt.id, user=patient, now=NOW)
    assert send_notification(appt.id, "cancellation", now=NOW) == "sent"


def test_patient_without_email_is_skipped_cleanly(appt, patient):
    patient.email = ""
    patient.save()
    assert send_notification(appt.id, "confirmation", now=NOW) == "no_recipient"
    assert NotificationLog.objects.count() == 0


# ---------- finding due reminders ----------

def test_24h_reminder_is_due_inside_its_window(appt):
    assert find_due_reminders(aware(9) - timedelta(hours=20)) == [(appt.id, "reminder_24h")]


def test_2h_reminder_is_due_inside_its_window(appt):
    assert find_due_reminders(aware(9) - timedelta(hours=1)) == [(appt.id, "reminder_2h")]


def test_nothing_is_due_outside_the_windows(appt):
    assert find_due_reminders(aware(9) - timedelta(hours=30)) == []
    assert find_due_reminders(aware(9) + timedelta(minutes=1)) == []


def test_a_sent_reminder_is_not_due_again(appt):
    now = aware(9) - timedelta(hours=20)
    send_notification(appt.id, "reminder_24h", now=now)
    assert find_due_reminders(now) == []


def test_cancelled_appointments_get_no_reminders(appt, patient):
    cancel_appointment(appointment_id=appt.id, user=patient, now=NOW)
    assert find_due_reminders(aware(9) - timedelta(hours=1)) == []


# ---------- triggers (celery runs inline in tests) ----------

def test_booking_sends_confirmation_after_commit(doctor, patient, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        book_appointment(doctor_id=doctor.id, patient=patient, start_time=aware(9), now=NOW)
    assert subjects() == ["Appointment confirmed"]


def test_nothing_is_sent_before_commit(doctor, patient):
    book_appointment(doctor_id=doctor.id, patient=patient, start_time=aware(9), now=NOW)
    assert mail.outbox == []  # the commit hook hasn't fired yet


def test_cancelling_sends_a_cancellation_notice(appt, patient, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        cancel_appointment(appointment_id=appt.id, user=patient, now=NOW)
    assert subjects() == ["Appointment cancelled"]


def test_rescheduling_sends_one_confirmation_and_no_cancellation(appt, patient, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        reschedule_appointment(appointment_id=appt.id, user=patient, new_start_time=aware(10), now=NOW)
    assert subjects() == ["Appointment confirmed"]


def test_failed_reschedule_queues_nothing(appt, patient, other_patient, doctor, django_capture_on_commit_callbacks):
    book_appointment(doctor_id=doctor.id, patient=other_patient, start_time=aware(10), now=NOW)
    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        with pytest.raises(SlotUnavailable):
            reschedule_appointment(appointment_id=appt.id, user=patient, new_start_time=aware(10), now=NOW)
    assert callbacks == []