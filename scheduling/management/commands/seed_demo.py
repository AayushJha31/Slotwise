from datetime import time

from django.core.management.base import BaseCommand
from django.db import transaction

from accounts.models import User
from scheduling.models import Doctor, WorkingHours


class Command(BaseCommand):
    help = "Create demo accounts and a doctor schedule. Safe to rerun."

    def add_arguments(self, parser):
        parser.add_argument("--password", required=True)

    @transaction.atomic
    def handle(self, *args, password, **options):
        accounts = [
            ("demo_patient", User.Role.PATIENT),
            ("demo_doctor", User.Role.DOCTOR),
            ("demo_reception", User.Role.RECEPTIONIST),
        ]
        users = {}
        for username, role in accounts:
            user, _ = User.objects.update_or_create(username=username, defaults={"role": role})
            user.set_password(password)
            user.save()
            users[username] = user

        doctor, _ = Doctor.objects.get_or_create(
            user=users["demo_doctor"],
            defaults={"specialization": "General Physician", "slot_minutes": 15},
        )
        doctor.working_hours.all().delete()
        WorkingHours.objects.bulk_create(
            [WorkingHours(doctor=doctor, weekday=d, start_time=time(9), end_time=time(17)) for d in range(5)]
        )
        self.stdout.write(self.style.SUCCESS("Demo data ready: demo_patient, demo_doctor, demo_reception."))