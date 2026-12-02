import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import Client
from sandcorp_kit.auth.models import ClientRoleAssignment, FederatedClient
from sandcorp_kit.perm.models import Role

pytestmark = pytest.mark.django_db


def test_health(client: Client) -> None:
    assert client.get("/healthz").status_code == 200


def test_kit_tables_are_migrated() -> None:
    tables = set(connection.introspection.table_names())
    for app in ("core", "audit", "auth", "jobs", "storage", "perm"):
        assert any(name.startswith(f"kit_{app}_") for name in tables), app
    assert sorted(Role.objects.get(key="design_bot").scopes) == ["design.read", "design.write"]


def test_models_match_migrations() -> None:
    call_command("makemigrations", "--check", "--dry-run", verbosity=0)


def test_mcp_without_token_is_401(client: Client) -> None:
    response = client.post("/mcp", data="{}", content_type="application/json")
    assert response.status_code == 401


def test_bot_command_registers_and_disables() -> None:
    call_command("design_vault_bot", "add", "bot-1", verbosity=0)
    call_command("design_vault_bot", "add", "bot-1", verbosity=0)
    assert ClientRoleAssignment.objects.count() == 1
    call_command("design_vault_bot", "disable", "bot-1", verbosity=0)
    assert not FederatedClient.objects.get(client_id="bot-1").active
    with pytest.raises(CommandError):
        call_command("design_vault_bot", "disable", "bot-2")
