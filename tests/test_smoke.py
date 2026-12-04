"""The backend starts and is consistent with itself."""
import pytest
from django.core.management import call_command


@pytest.mark.django_db
def test_healthy_endpoint(client):
    """The backend's compose healthcheck on the dev and prod servers calls this endpoint."""
    response = client.get("/healthy/")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.django_db
def test_models_and_migrations_are_in_sync():
    """Guard: fails when a model change is committed without its migration."""
    call_command("makemigrations", "backend", "--check", "--dry-run", verbosity=0)
