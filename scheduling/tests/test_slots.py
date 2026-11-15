from datetime import date, datetime, time

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone

from scheduling.models import Appointment, Doctor, TimeOff, WorkingHours
from scheduling.services.slots import get_available_slots

User = get_user_model()

MONDAY = date(2030, 1, 7)  # a Monday far in the future


def aware(d, h, m=0):
  return timezone.make_aware(datetime.combine(d, time(h, m)))


EARLY = aware(date(2030, 1, 1), 8)  # "now" well before the test day


@pytest.fixture
def doctor(db):
  user = User.objects.create_user("drsmith", password="x", role="doctor")
  doc = Doctor.objects.create(user=user, specialization="General", slot_minutes=30)
  WorkingHours.objects.create(doctor=doc, weekday=0, start_time=time(9), end_time=time(11))
  return doc


@pytest.fixture
def patient(db):
  return User.objects.create_user("pat", password="x", role="patient")


def book(doctor, patient, start, status=Appointment.Status.BOOKED):
  return Appointment.objects.create(
      doctor=doctor, patient=patient, start_time=start,
      end_time=start + timezone.timedelta(minutes=30), status=status,
  )


def test_generates_slots_from_working_hours(doctor):
  slots = get_available_slots(doctor, MONDAY, now=EARLY)
  assert slots == [aware(MONDAY, 9), aware(MONDAY, 9, 30), aware(MONDAY, 10), aware(MONDAY, 10, 30)]


def test_no_slots_on_non_working_day(doctor):
  assert get_available_slots(doctor, date(2030, 1, 8), now=EARLY) == []  # Tuesday


def test_booked_slot_is_excluded(doctor, patient):
  book(doctor, patient, aware(MONDAY, 9, 30))
  slots = get_available_slots(doctor, MONDAY, now=EARLY)
  assert aware(MONDAY, 9, 30) not in slots
  assert len(slots) == 3


def test_cancelled_slot_becomes_available_again(doctor, patient):
  book(doctor, patient, aware(MONDAY, 9, 30), status=Appointment.Status.CANCELLED)
  assert len(get_available_slots(doctor, MONDAY, now=EARLY)) == 4


def test_past_slots_are_excluded(doctor):
  now = aware(MONDAY, 10)  # exactly 10:00 -> 10:00 slot is not bookable
  assert get_available_slots(doctor, MONDAY, now=now) == [aware(MONDAY, 10, 30)]


def test_time_off_blocks_whole_day(doctor):
  TimeOff.objects.create(doctor=doctor, start_date=MONDAY, end_date=MONDAY, reason="Leave")
  assert get_available_slots(doctor, MONDAY, now=EARLY) == []


def test_multiple_working_ranges(doctor):
  WorkingHours.objects.create(doctor=doctor, weekday=0, start_time=time(14), end_time=time(15))
  assert len(get_available_slots(doctor, MONDAY, now=EARLY)) == 6


def test_overlapping_ranges_do_not_duplicate_slots(doctor):
  WorkingHours.objects.create(doctor=doctor, weekday=0, start_time=time(10), end_time=time(12))
  slots = get_available_slots(doctor, MONDAY, now=EARLY)
  assert len(slots) == len(set(slots)) == 6  # 9:00 to 12:00


def test_slot_must_fit_inside_working_hours(doctor):
  doctor.slot_minutes = 45
  doctor.save()
  # 9:00-11:00 with 45-min slots: 9:00, 9:45 fit; 10:30 would end at 11:15
  assert len(get_available_slots(doctor, MONDAY, now=EARLY)) == 2