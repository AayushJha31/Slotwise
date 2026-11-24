from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from rest_framework import serializers

from .models import Doctor

from accounts.models import User
from .models import Appointment 

class DoctorSerializer(serializers.ModelSerializer):
  name = serializers.SerializerMethodField()

  class Meta:
      model = Doctor
      fields = ["id", "name", "specialization", "slot_minutes"]

  def get_name(self, obj):
      return obj.user.get_full_name() or obj.user.username


class SlotQuerySerializer(serializers.Serializer):
  """Validates the ?date= query parameter."""

  date = serializers.DateField()

  def validate_date(self, value):
      today = timezone.localdate()
      if value < today:
          raise serializers.ValidationError("Date cannot be in the past.")
      if value > today + timedelta(days=settings.SLOTWISE_MAX_DAYS_AHEAD):
          raise serializers.ValidationError(
              f"Bookings can only be viewed up to {settings.SLOTWISE_MAX_DAYS_AHEAD} days ahead."
          )
      return value

class AppointmentSerializer(serializers.ModelSerializer):
    doctor_name = serializers.StringRelatedField(source="doctor", read_only=True)

    class Meta:
        model = Appointment
        fields = ["id", "doctor", "doctor_name", "patient", "start_time", "end_time", "status", "created_at", "arrived_at"]
        read_only_fields = fields


def _validate_booking_time(value):
    now = timezone.now()
    if value <= now:
        raise serializers.ValidationError("Cannot book a time in the past.")
    if value > now + timedelta(days=settings.SLOTWISE_MAX_DAYS_AHEAD):
        raise serializers.ValidationError(
            f"Bookings are open up to {settings.SLOTWISE_MAX_DAYS_AHEAD} days ahead."
        )
    return value


class AppointmentCreateSerializer(serializers.Serializer):
    doctor = serializers.PrimaryKeyRelatedField(queryset=Doctor.objects.all())
    start_time = serializers.DateTimeField()
    # Receptionists may book on behalf of a patient; ignored for everyone else.
    patient = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.filter(role=User.Role.PATIENT), required=False
    )

    def validate_start_time(self, value):
        return _validate_booking_time(value)


class RescheduleSerializer(serializers.Serializer):
    start_time = serializers.DateTimeField()

    def validate_start_time(self, value):
        return _validate_booking_time(value)

class ScheduleAppointmentSerializer(serializers.ModelSerializer):
    patient_name = serializers.SerializerMethodField()
    doctor_name = serializers.StringRelatedField(source="doctor", read_only=True)

    class Meta:
        model = Appointment
        fields = [
            "id", "doctor", "doctor_name", "patient", "patient_name",
            "start_time", "end_time", "status", "arrived_at", "needs_review",
        ]
        read_only_fields = fields

    def get_patient_name(self, obj):
        return obj.patient.get_full_name() or obj.patient.username