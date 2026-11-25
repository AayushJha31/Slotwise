from datetime import time, timedelta

import factory
from django.contrib.auth import get_user_model
from django.utils import timezone

from scheduling.models import Appointment, Doctor, WorkingHours

User = get_user_model()


class UserFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = User

    username = factory.Sequence(lambda n: f"user{n}")
    email = factory.LazyAttribute(lambda o: f"{o.username}@example.com")
    password = "x"
    role = "patient"

    @classmethod
    def _create(cls, model_class, *args, **kwargs):
        # create_user hashes the password properly
        return model_class.objects.create_user(*args, **kwargs)


class DoctorFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Doctor
        skip_postgeneration_save = True

    user = factory.SubFactory(UserFactory, role="doctor")
    specialization = "General"
    slot_minutes = 30

    @factory.post_generation
    def with_hours(self, create, extracted, **kwargs):
        """Mondays 09:00-11:00 by default. Pass with_hours=False for no schedule."""
        if create and extracted is not False:
            WorkingHours.objects.create(doctor=self, weekday=0, start_time=time(9), end_time=time(11))


class AppointmentFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Appointment

    doctor = factory.SubFactory(DoctorFactory)
    patient = factory.SubFactory(UserFactory)
    start_time = factory.LazyFunction(lambda: timezone.now() + timedelta(days=1))
    end_time = factory.LazyAttribute(lambda o: o.start_time + timedelta(minutes=o.doctor.slot_minutes))
    status = "booked"