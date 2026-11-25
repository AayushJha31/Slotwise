from django.contrib import admin

from .models import Appointment, Doctor, TimeOff, WorkingHours


class WorkingHoursInline(admin.TabularInline):
    model = WorkingHours
    extra = 1

class TimeOffInline(admin.TabularInline):
    model = TimeOff
    extra = 0

@admin.register(Doctor)
class DoctorAdmin(admin.ModelAdmin):
    list_display = ("__str__", "specialization", "slot_minutes")
    inlines = [WorkingHoursInline, TimeOffInline]

@admin.register(Appointment)
class AppointmentAdmin(admin.ModelAdmin):
    list_display = ("doctor", "patient", "start_time", "end_time", "status", "created_at")
    list_filter = ("status", "doctor")
