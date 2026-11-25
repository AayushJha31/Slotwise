from datetime import date, datetime, timedelta

from django.utils import timezone

from scheduling.models import Appointment, Doctor


def get_available_slots(doctor: Doctor, day: date, now: datetime | None = None) -> list[datetime]:
  now = now or timezone.now()
  tz = timezone.get_current_timezone()

  if doctor.time_off.filter(start_date__lte=day, end_date__gte=day).exists():
      return []

  step = timedelta(minutes=doctor.slot_minutes)
  candidates: set[datetime] = set() 

  for wh in doctor.working_hours.filter(weekday=day.weekday()):
      cursor = timezone.make_aware(datetime.combine(day, wh.start_time), tz)
      end = timezone.make_aware(datetime.combine(day, wh.end_time), tz)
      while cursor + step <= end: 
          candidates.add(cursor)
          cursor += step

  if not candidates:
      return []

  day_start = timezone.make_aware(datetime.combine(day, datetime.min.time()), tz)
  day_end = timezone.make_aware(datetime.combine(day + timedelta(days=1), datetime.min.time()), tz)
  booked = set(
      Appointment.objects.filter(
          doctor=doctor,
          status=Appointment.Status.BOOKED,
          start_time__gte=day_start,
          start_time__lt=day_end,
      ).values_list("start_time", flat=True)
  )

  return sorted(slot for slot in candidates if slot > now and slot not in booked)