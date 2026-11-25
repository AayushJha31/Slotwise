import pytest
from django.core.cache import cache

from factories import DoctorFactory, UserFactory


@pytest.fixture(autouse=True)
def clear_cache():
    cache.clear()  # throttle counters live in the cache


@pytest.fixture(autouse=True)
def celery_eager():
    from config.celery import app

    app.conf.task_always_eager = True  # .delay() runs in-process, no Redis needed


@pytest.fixture(autouse=True)
def fast_password_hasher(settings):
    # Real hashers are deliberately slow; tests don't need that.
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]


@pytest.fixture
def doctor(db):
    return DoctorFactory(user__username="drsmith")


@pytest.fixture
def patient(db):
    return UserFactory(username="pat", email="pat@example.com")


@pytest.fixture
def other_patient(db):
    return UserFactory(username="pat2", email="pat2@example.com")


@pytest.fixture
def receptionist(db):
    return UserFactory(username="recep", role="receptionist")