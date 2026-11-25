from django.urls import path

from . import views

urlpatterns = [
    path("doctors/", views.DoctorListView.as_view(), name="doctor-list"),
    path("doctors/<int:pk>/slots/", views.DoctorSlotsView.as_view(), name="doctor-slots"),
    path("appointments/", views.AppointmentListCreateView.as_view(), name="appointment-list-create"),
    path("appointments/<int:pk>/cancel/", views.AppointmentCancelView.as_view(), name="appointment-cancel"),
    path("appointments/<int:pk>/reschedule/", views.AppointmentRescheduleView.as_view(), name="appointment-reschedule"),
    path("appointments/<int:pk>/complete/", views.AppointmentCompleteView.as_view(), name="appointment-complete"),
    path("appointments/<int:pk>/no-show/", views.AppointmentNoShowView.as_view(), name="appointment-no-show"),
    path("appointments/<int:pk>/arrive/", views.AppointmentArriveView.as_view(), name="appointment-arrive"),
    path("schedule/today/", views.DailyScheduleView.as_view(), name="schedule-today"),
]