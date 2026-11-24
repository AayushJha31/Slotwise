import logging

from django.db import transaction

logger = logging.getLogger(__name__)


def enqueue_notification(appointment_id, kind):
    """Queue a notification only after the surrounding transaction commits."""

    def _enqueue():
        from .tasks import send_notification_task  # imported lazily to avoid circular imports

        try:
            send_notification_task.delay(appointment_id, kind)
        except Exception:
            # A broker outage must never break a booking. The reminder sweep still covers it.
            logger.exception("Could not queue %s for appointment %s", kind, appointment_id)

    transaction.on_commit(_enqueue)