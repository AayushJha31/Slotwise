import logging
from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from scheduling.models import Appointment

from .models import NotificationLog

logger = logging.getLogger(__name__)
Kind = NotificationLog.Kind


def _still_relevant(appt, kind, now) -> bool:
    """Re-check at send time: the appointment may have changed since the task was queued."""
    if kind == Kind.CANCELLATION:
        return appt.status == Appointment.Status.CANCELLED
    if appt.status != Appointment.Status.BOOKED:
        return False
    if kind == Kind.CONFIRMATION:
        return True
    return appt.start_time > now  # reminders make no sense once the time has passed


def render_message(appt, kind) -> tuple[str, str]:
    when = timezone.localtime(appt.start_time).strftime("%A, %d %b %Y at %I:%M %p")
    name = appt.patient.first_name or appt.patient.username
    doctor = str(appt.doctor)

    if kind == Kind.CONFIRMATION:
        subject, line = "Appointment confirmed", f"Your appointment with {doctor} is confirmed for {when}."
    elif kind == Kind.CANCELLATION:
        subject, line = "Appointment cancelled", f"Your appointment with {doctor} on {when} has been cancelled."
    else:
        subject, line = "Appointment reminder", f"Reminder: you have an appointment with {doctor} on {when}."

    return subject, f"Hello {name},\n\n{line}\n\nSlotWise"


def send_notification(appointment_id, kind, now=None) -> str:
    """Send one notification at most once. Returns what happened (useful for tests and logs)."""
    now = now or timezone.now()

    with transaction.atomic():
        try:
            appt = Appointment.objects.select_related("doctor__user", "patient").get(pk=appointment_id)
        except Appointment.DoesNotExist:
            return "missing"

        if not _still_relevant(appt, kind, now):
            return "skipped"
        if not appt.patient.email:
            return "no_recipient"

        # The unique constraint makes this safe even if two workers run it simultaneously.
        _, created = NotificationLog.objects.get_or_create(
            appointment=appt,
            kind=kind,
            channel=NotificationLog.Channel.EMAIL,
            defaults={"recipient": appt.patient.email},
        )
        if not created:
            return "duplicate"

        subject, body = render_message(appt, kind)
        # If sending raises, the transaction rolls back and the log row disappears,
        # so the Celery retry can try again.
        send_mail(subject, body, None, [appt.patient.email])
        return "sent"


def find_due_reminders(now=None) -> list[tuple[int, str]]:
    """
    Each reminder owns a time window ending at its lead time and starting at the next shorter one:
    with 24h and 2h reminders, the 24h one covers (2h, 24h] and the 2h one covers (0, 2h].
    A booking made 1 hour ahead therefore gets only the 2-hour reminder, not both at once.
    """
    now = now or timezone.now()
    due = []
    lower = 0
    for kind, hours in sorted(settings.SLOTWISE_REMINDERS, key=lambda r: r[1]):
        appointments = (
            Appointment.objects.filter(
                status=Appointment.Status.BOOKED,
                start_time__gt=now + timedelta(hours=lower),
                start_time__lte=now + timedelta(hours=hours),
            )
            .exclude(notifications__kind=kind)
            .values_list("id", flat=True)
        )
        due.extend((appt_id, kind) for appt_id in appointments)
        lower = hours
    return due