from celery import shared_task

from . import services


@shared_task(
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,      # 1s, 2s, 4s, 8s...
    retry_backoff_max=600,
    retry_jitter=True,
    max_retries=5,
)
def send_notification_task(self, appointment_id, kind):
    return services.send_notification(appointment_id, kind)


@shared_task
def send_due_reminders():
    due = services.find_due_reminders()
    for appointment_id, kind in due:
        send_notification_task.delay(appointment_id, kind)
    return len(due)