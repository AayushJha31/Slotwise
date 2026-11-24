from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics
from rest_framework.permissions import AllowAny 
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Doctor
from .serializers import DoctorSerializer, SlotQuerySerializer
from .services.slots import get_available_slots
from rest_framework import status
from rest_framework.permissions import IsAuthenticated

from accounts.models import User
from .models import Appointment
from .serializers import AppointmentCreateSerializer, AppointmentSerializer, RescheduleSerializer

from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated   # remove AllowAny

from accounts.permissions import IsDoctor, IsPatient, IsReceptionist

from .serializers import (
    AppointmentCreateSerializer,
    AppointmentSerializer,
    DoctorSerializer,
    RescheduleSerializer,
    ScheduleAppointmentSerializer,
    SlotQuerySerializer,
)
from .services.booking import (
    BookingError,
    book_appointment,
    cancel_appointment,
    mark_arrived,
    mark_completed,
    mark_no_show,
    reschedule_appointment,
)
from .services.schedule import get_daily_schedule

class DoctorListView(generics.ListAPIView):
  serializer_class = DoctorSerializer
  permission_classes = [IsAuthenticated]

  def get_queryset(self):
    qs = Doctor.objects.select_related("user").order_by("id")
    specialization = self.request.query_params.get("specialization")
    if specialization:
        qs = qs.filter(specialization__iexact=specialization)
    return qs


class DoctorSlotsView(APIView):
  permission_classes = [IsAuthenticated]

  def get(self, request, pk):
    doctor = get_object_or_404(Doctor, pk=pk)

    query = SlotQuerySerializer(data=request.query_params)
    query.is_valid(raise_exception=True)
    day = query.validated_data["date"]

    slots = get_available_slots(doctor, day)
    return Response(
        {
            "doctor": doctor.id,
            "date": day.isoformat(),
            "slot_minutes": doctor.slot_minutes,
            "slots": [timezone.localtime(s).isoformat() for s in slots],
        }
    )

def _error(exc: BookingError):
    return Response({"detail": str(exc), "code": exc.code}, status=exc.status_code)


def _visible_appointments(user):
    if user.is_superuser or user.role == User.Role.RECEPTIONIST:
        return Appointment.objects.all()
    if user.role == User.Role.DOCTOR:
        return Appointment.objects.filter(doctor__user=user)
    return Appointment.objects.filter(patient=user)


class AppointmentListCreateView(APIView):
    def get_permissions(self):
        if self.request.method == "POST":
            # Doctors don't book appointments for themselves.
            return [(IsPatient | IsReceptionist)()]
        return [IsAuthenticated()]  # each role sees only its own slice (see _visible_appointments)

    def get(self, request):
        qs = _visible_appointments(request.user).select_related("doctor__user").order_by("-start_time")
        return Response(AppointmentSerializer(qs, many=True).data)

    def post(self, request):
        serializer = AppointmentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        if request.user.role == User.Role.RECEPTIONIST:
            if not data.get("patient"):
                raise ValidationError({"patient": "Required when booking on behalf of a patient."})
            patient = data["patient"]
        else:
            patient = request.user  # patients can only ever book for themselves

        try:
            appt = book_appointment(
                doctor_id=data["doctor"].pk, patient=patient, start_time=data["start_time"]
            )
        except BookingError as exc:
            return _error(exc)
        return Response(AppointmentSerializer(appt).data, status=status.HTTP_201_CREATED)

class AppointmentCancelView(APIView):
    permission_classes = [IsPatient | IsReceptionist]

    def post(self, request, pk):
        try:
            appt = cancel_appointment(appointment_id=pk, user=request.user)
        except BookingError as exc:
            return _error(exc)
        return Response(AppointmentSerializer(appt).data)


class AppointmentRescheduleView(APIView):
    permission_classes = [IsPatient | IsReceptionist]

    def post(self, request, pk):
        serializer = RescheduleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            appt = reschedule_appointment(
                appointment_id=pk, user=request.user, new_start_time=serializer.validated_data["start_time"]
            )
        except BookingError as exc:
            return _error(exc)
        return Response(AppointmentSerializer(appt).data)

class AppointmentCompleteView(APIView):
    permission_classes = [IsDoctor | IsReceptionist]

    def post(self, request, pk):
        try:
            appt = mark_completed(appointment_id=pk, user=request.user)
        except BookingError as exc:
            return _error(exc)
        return Response(AppointmentSerializer(appt).data)


class AppointmentNoShowView(APIView):
    permission_classes = [IsDoctor | IsReceptionist]

    def post(self, request, pk):
        try:
            appt = mark_no_show(appointment_id=pk, user=request.user)
        except BookingError as exc:
            return _error(exc)
        return Response(AppointmentSerializer(appt).data)

class AppointmentArriveView(APIView):
    permission_classes = [IsReceptionist]

    def post(self, request, pk):
        try:
            appt = mark_arrived(appointment_id=pk, user=request.user)
        except BookingError as exc:
            return _error(exc)
        return Response(AppointmentSerializer(appt).data)


class DailyScheduleView(APIView):
    permission_classes = [IsDoctor | IsReceptionist]

    def get(self, request):
        doctor_id = request.query_params.get("doctor")
        if doctor_id is not None and not doctor_id.isdigit():
            raise ValidationError({"doctor": "Must be a number."})

        day = timezone.localdate()
        appointments, queue = get_daily_schedule(
            user=request.user, day=day, doctor_id=int(doctor_id) if doctor_id else None
        )
        return Response(
            {
                "date": day.isoformat(),
                "appointments": ScheduleAppointmentSerializer(appointments, many=True).data,
                "queue": [
                    {
                        "position": entry["position"],
                        "appointment": entry["appointment"].id,
                        "doctor": entry["appointment"].doctor_id,
                        "patient_name": entry["appointment"].patient.get_full_name()
                        or entry["appointment"].patient.username,
                        "arrived_at": entry["appointment"].arrived_at,
                    }
                    for entry in queue
                ],
            }
        )