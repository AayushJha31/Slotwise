from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
  class Role(models.TextChoices):
    PATIENT = "patient", "Patient"
    DOCTOR = "doctor", "Doctor"
    RECEPTIONIST = "receptionist", "Receptionist"

  role = models.CharField(
    max_length=20,
    choices=Role.choices,
    default=Role.PATIENT
  )

  phone = models.CharField(max_length=15, blank=True, null=True)