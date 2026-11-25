import statistics
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from datetime import time as dtime

import requests
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
from rest_framework_simplejwt.tokens import RefreshToken

from accounts.models import User
from scheduling.models import Appointment, Doctor, WorkingHours

SLOTS_PER_DAY = 32  # 09:00 to 17:00 in 15-minute slots


class Command(BaseCommand):
    help = "Fire concurrent booking requests at a running dev server and verify there are no double bookings."

    def add_arguments(self, parser):
        parser.add_argument("--base-url", default="http://localhost:8000")
        parser.add_argument("--contenders", type=int, default=50)

    def handle(self, *args, base_url, contenders, **options):
        if not settings.DEBUG:
            raise CommandError("Refusing to create load-test data while DEBUG is off.")

        doctor = self._seed_doctor()
        patients = self._seed_patients(contenders + SLOTS_PER_DAY)
        tokens = {p.id: str(RefreshToken.for_user(p).access_token) for p in patients}
        today = timezone.localdate()

        # Scenario A: everyone fights for the same slot.
        slot = self._at(today + timedelta(days=2), dtime(10))
        racers = patients[:contenders]
        results = self._fire([(base_url, tokens[p.id], doctor.id, slot) for p in racers])
        codes = self._report(f"A) {contenders} patients, ONE slot", results)
        booked = Appointment.objects.filter(doctor=doctor, start_time=slot, status="booked").count()
        self.stdout.write(f"  bookings in database for that slot: {booked}")
        if codes.get(201, 0) != 1 or codes.get(409, 0) != contenders - 1 or booked != 1:
            raise CommandError("Scenario A FAILED: expected exactly one 201 and one booking.")

        # Scenario B: everyone books a different slot; the lock must not reject valid bookings.
        first = self._at(today + timedelta(days=3), dtime(9))
        spread = patients[contenders : contenders + SLOTS_PER_DAY]
        jobs = [
            (base_url, tokens[p.id], doctor.id, first + timedelta(minutes=15 * i))
            for i, p in enumerate(spread)
        ]
        codes = self._report(f"B) {SLOTS_PER_DAY} patients, {SLOTS_PER_DAY} different slots", self._fire(jobs))
        day_start = first
        total = Appointment.objects.filter(
            doctor=doctor, status="booked", start_time__gte=day_start, start_time__lt=day_start + timedelta(days=1)
        ).count()
        self.stdout.write(f"  bookings in database for that day: {total}")
        if codes.get(201, 0) != SLOTS_PER_DAY or total != SLOTS_PER_DAY:
            raise CommandError("Scenario B FAILED: every patient should have booked their own slot.")

        self.stdout.write(self.style.SUCCESS("\nAll scenarios passed: zero double bookings."))

    # ---------- seeding ----------

    def _seed_doctor(self):
        user, _ = User.objects.get_or_create(username="lt_doctor", defaults={"role": User.Role.DOCTOR})
        doctor, _ = Doctor.objects.get_or_create(
            user=user, defaults={"specialization": "LoadTest", "slot_minutes": 15}
        )
        Appointment.objects.filter(doctor=doctor).delete()  # makes the command safe to rerun
        doctor.working_hours.all().delete()
        WorkingHours.objects.bulk_create(
            [WorkingHours(doctor=doctor, weekday=d, start_time=dtime(9), end_time=dtime(17)) for d in range(7)]
        )
        return doctor

    def _seed_patients(self, count):
        names = [f"lt_p{i:03d}" for i in range(count)]
        existing = set(User.objects.filter(username__in=names).values_list("username", flat=True))
        new = []
        for name in names:
            if name not in existing:
                user = User(username=name, role=User.Role.PATIENT)  # no email: no notifications are queued
                user.set_unusable_password()
                new.append(user)
        User.objects.bulk_create(new)
        return list(User.objects.filter(username__in=names).order_by("username"))

    # ---------- firing and reporting ----------

    @staticmethod
    def _at(day, t):
        return timezone.make_aware(datetime.combine(day, t))

    @staticmethod
    def _post(base_url, token, doctor_id, start):
        began = time.perf_counter()
        response = requests.post(
            f"{base_url}/api/appointments/",
            json={"doctor": doctor_id, "start_time": start.isoformat()},
            headers={"Authorization": f"Bearer {token}"},
            timeout=30,
        )
        return response.status_code, time.perf_counter() - began

    def _fire(self, jobs):
        barrier = threading.Barrier(len(jobs))

        def worker(job):
            barrier.wait()  # release every request at the same moment
            return self._post(*job)

        with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
            return list(pool.map(worker, jobs))

    def _report(self, title, results):
        codes = Counter(code for code, _ in results)
        latencies = sorted(seconds for _, seconds in results)
        p50 = statistics.median(latencies)
        p95 = latencies[int(0.95 * (len(latencies) - 1))]
        self.stdout.write(f"\n{title}")
        self.stdout.write(f"  statuses: {dict(codes)}")
        self.stdout.write(
            f"  latency:  p50={p50 * 1000:.0f} ms  p95={p95 * 1000:.0f} ms  max={latencies[-1] * 1000:.0f} ms"
        )
        return codes