from celery import shared_task

from scheduling.services.maintenance import flag_stale_appointments as flag_stale


@shared_task
def flag_stale_appointments():
    return flag_stale()