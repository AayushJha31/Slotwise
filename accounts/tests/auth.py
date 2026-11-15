import pytest
from rest_framework.test import APIClient

from accounts.models import User

pytestmark = pytest.mark.django_db

STRONG = "Str0ng-pass-123"


def login(client, username="pat", password="x"):
    return client.post("/api/auth/login/", {"username": username, "password": password}, format="json")


def test_register_always_creates_a_patient_even_if_role_is_sent():
    r = APIClient().post(
        "/api/auth/register/", {"username": "newbie", "password": STRONG, "role": "doctor"}, format="json"
    )
    assert r.status_code == 201
    assert User.objects.get(username="newbie").role == "patient"
    assert "password" not in r.json()


def test_register_rejects_weak_password():
    r = APIClient().post("/api/auth/register/", {"username": "weak", "password": "123"}, format="json")
    assert r.status_code == 400


def test_login_then_me(patient):
    client = APIClient()
    access = login(client).json()["access"]
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
    me = client.get("/api/auth/me/")
    assert me.status_code == 200
    assert me.json()["username"] == "pat" and me.json()["role"] == "patient"


def test_login_with_wrong_password_fails(patient):
    assert login(APIClient(), password="nope").status_code == 401


def test_me_requires_a_token():
    assert APIClient().get("/api/auth/me/").status_code == 401


def test_logout_invalidates_the_refresh_token(patient):
    client = APIClient()
    tokens = login(client).json()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")

    assert client.post("/api/auth/logout/", {"refresh": tokens["refresh"]}, format="json").status_code == 204
    r = client.post("/api/auth/refresh/", {"refresh": tokens["refresh"]}, format="json")
    assert r.status_code == 401


def test_register_is_rate_limited():
    client = APIClient()
    for i in range(5):
        client.post("/api/auth/register/", {"username": f"u{i}", "password": STRONG}, format="json")
    r = client.post("/api/auth/register/", {"username": "u5", "password": STRONG}, format="json")
    assert r.status_code == 429