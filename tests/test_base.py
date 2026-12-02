import pytest
from django.core.management import call_command
from django.db import connection
from django.test import Client
from sandcorp_kit.perm.models import Role

pytestmark = pytest.mark.django_db


def test_health(client: Client) -> None:
    assert client.get("/healthz").status_code == 200


def test_kit_tables_are_migrated() -> None:
    tables = set(connection.introspection.table_names())
    for app in ("core", "audit", "auth", "jobs", "storage", "perm"):
        assert any(name.startswith(f"kit_{app}_") for name in tables), app
    assert sorted(Role.objects.get(key="design_bot").scopes) == ["design.read", "design.write"]
    assert Role.objects.get(key="design_reader").scopes == ["design.read"]


def test_models_match_migrations() -> None:
    call_command("makemigrations", "--check", "--dry-run", verbosity=0)


def test_mcp_without_token_is_401(client: Client) -> None:
    response = client.post("/mcp", data="{}", content_type="application/json")
    assert response.status_code == 401
