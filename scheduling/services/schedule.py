from datetime import datetime, time, timedelta

from django.utils import timezone

from accounts.models import User
from scheduling.models import Appointment


def get_daily_schedule(*, user, day, doctor_id=None):
    """Return (appointments in time order, queue entries in arrival order) for one day."""
    tz = timezone.get_current_timezone()
    start = timezone.make_aware(datetime.combine(day, time.min), tz)
    end = timezone.make_aware(datetime.combine(day + timedelta(days=1), time.min), tz)

    qs = (
        Appointment.objects.select_related("doctor__user", "patient")
        .filter(start_time__gte=start, start_time__lt=end)
        .exclude(status=Appointment.Status.CANCELLED)
    )
    if user.role == User.Role.DOCTOR and not user.is_superuser:
        qs = qs.filter(doctor__user=user)  # doctors only ever see their own day
    elif doctor_id:
        qs = qs.filter(doctor_id=doctor_id)

    appointments = list(qs.order_by("start_time"))

    waiting = sorted(
        (a for a in appointments if a.status == Appointment.Status.BOOKED and a.arrived_at),
        key=lambda a: a.arrived_at,
    )
    # Queue positions are per doctor: each doctor has their own waiting room line.
    counters: dict[int, int] = {}
    queue = []
    for appt in waiting:
        counters[appt.doctor_id] = counters.get(appt.doctor_id, 0) + 1
        queue.append({"position": counters[appt.doctor_id], "appointment": appt})

    return appointments, queue