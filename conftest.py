from datetime import time

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache

from scheduling.models import Doctor, WorkingHours

User = get_user_model()


@pytest.fixture(autouse=True)
def clear_cache():
    cache.clear()  # throttle counters live in the cache


@pytest.fixture
def doctor(db):
    user = User.objects.create_user("drsmith", password="x", role="doctor")
    doc = Doctor.objects.create(user=user, specialization="General", slot_minutes=30)
    WorkingHours.objects.create(doctor=doc, weekday=0, start_time=time(9), end_time=time(11))
    return doc


@pytest.fixture
def patient(db):
    return User.objects.create_user("pat", password="x", role="patient", email="pat@example.com")


@pytest.fixture
def other_patient(db):
    return User.objects.create_user("pat2", password="x", role="patient", email="pat2@example.com")


@pytest.fixture
def receptionist(db):
    return User.objects.create_user("recep", password="x", role="receptionist")

@pytest.fixture(autouse=True)
def celery_eager():
    from config.celery import app

    app.conf.task_always_eager = True