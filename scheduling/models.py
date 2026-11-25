from django.conf import settings
from django.db import models
from django.db.models import F, Q


class Doctor(models.Model):
  user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="doctor_profile")


  specialization = models.CharField(max_length=100)
  slot_minutes = models.PositiveSmallIntegerField(default=15)
  
  def __str__(self):
    return f"Dr. {self.user.get_full_name() or self.user.username}"

class WorkingHours(models.Model):
  doctor = models.ForeignKey(Doctor, on_delete=models.CASCADE, related_name="working_hours")
  weekday = models.PositiveSmallIntegerField(choices=[(i, day) for i, day in enumerate(['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'])])
  start_time = models.TimeField()
  end_time = models.TimeField()

  class Meta:
    constraints = [
      models.CheckConstraint(
        condition=Q(end_time__gt=F('start_time')),
        name='working_hours_end_after_start_time'
      )
    ]

class Appointment(models.Model):
  class Status(models.TextChoices):
    BOOKED = 'booked', 'Booked'
    CANCELLED = 'cancelled', 'Cancelled'
    COMPLETED = 'completed', 'Completed'
    NO_SHOW = 'no_show', 'No Show'

  doctor = models.ForeignKey(Doctor, on_delete=models.CASCADE, related_name="appointments")
  patient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="appointments")
  start_time = models.DateTimeField()
  end_time = models.DateTimeField()
  status = models.CharField(max_length=20, choices=Status.choices, default=Status.BOOKED)
  created_at = models.DateTimeField(auto_now_add=True)
  arrived_at = models.DateTimeField(null=True, blank=True)   # set when the patient reaches the clinic
  needs_review = models.BooleanField(default=False)   

  class Meta:
    constraints = [
      models.UniqueConstraint(
      fields=['doctor', 'start_time'],
      condition=Q(status = "booked"),
      name='unique_active_slot_per_doctor'
    ),
      models.CheckConstraint(
                condition=Q(end_time__gt=F("start_time")), name="appointment_end_after_start"
            ),
    ]
    indexes = [models.Index(fields=["doctor", "start_time"])]

class TimeOff(models.Model):
    """Inclusive date range when a doctor is unavailable (leave, holiday)."""

    doctor = models.ForeignKey(Doctor, on_delete=models.CASCADE, related_name="time_off")
    start_date = models.DateField()
    end_date = models.DateField()
    reason = models.CharField(max_length=200, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(end_date__gte=F("start_date")), name="time_off_end_not_before_start"
            ),
        ]
        indexes = [models.Index(fields=["doctor", "start_date", "end_date"])]