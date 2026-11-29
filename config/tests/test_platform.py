import pytest
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db


def test_health_endpoint_reports_ok():
    r = APIClient().get("/health/")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_openapi_schema_is_served_and_documents_the_booking_endpoint():
    r = APIClient().get("/api/schema/", {"format": "json"})
    assert r.status_code == 200
    assert "/api/appointments/" in r.json()["paths"]