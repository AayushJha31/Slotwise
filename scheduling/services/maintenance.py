from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from scheduling.models import Appointment


def flag_stale_appointments(now=None) -> int:
    """Flag booked appointments that ended long ago without an outcome (FR-17)."""
    now = now or timezone.now()
    cutoff = now - timedelta(minutes=settings.SLOTWISE_STALE_AFTER_MINUTES)
    return Appointment.objects.filter(
        status=Appointment.Status.BOOKED, needs_review=False, end_time__lt=cutoff
    ).update(needs_review=True)