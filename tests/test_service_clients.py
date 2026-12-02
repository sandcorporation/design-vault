"""디자인 봇 등록은 키트 서비스 클라이언트 — 등록하면 `/mcp` 가 열리고 끄면 닫힌다."""

from io import StringIO

import pytest
from django.core.management import call_command
from sandcorp_kit.auth.testing import FakeIssuer
from sandcorp_kit.core.clock import FixedClock

from tests.bot import Bot
from tests.factories import disable_bot_client
from vault.requests import create_request

pytestmark = pytest.mark.django_db


def _request() -> int:
    return create_request("https://public.example.test/", source_type="url").pk


def test_registered_bot_writes_and_disabled_bot_is_refused(bot: Bot) -> None:
    made = _request()
    assert bot.ok("claim_request", id=made)["claim_id"]
    disable_bot_client(bot.client_id)
    response = bot.rpc("list_requests", {})
    assert response.status_code == 401


def test_unregistered_client_is_refused(idp: FakeIssuer, clock: FixedClock) -> None:
    stranger = Bot(idp, client_id="stranger", role=None)
    assert stranger.rpc("list_requests", {}).status_code == 401


def test_reader_role_cannot_write_even_with_write_scope_token(
    idp: FakeIssuer, clock: FixedClock
) -> None:
    made = _request()
    reader = Bot(idp, client_id="reader", role="design_reader")
    assert reader.ok("list_requests")["requests"]
    body = reader.rpc("claim_request", {"id": made}).json()
    assert "error" in body or body["result"]["isError"], body


def test_documented_commands(idp: FakeIssuer, clock: FixedClock) -> None:
    """`docs/operations.md` 의 등록·끄기 명령 그대로."""
    bot = Bot(idp, client_id="from-command", role=None)
    target = [idp.iss, bot.client_id]
    out = StringIO()
    call_command("kit_clients", "federated", "add", *target, "design_bot", stdout=out)
    assert bot.ok("claim_request", id=_request())["claim_id"]
    call_command("kit_clients", "federated", "disable", *target, stdout=out)
    assert bot.rpc("list_requests", {}).status_code == 401
    assert out.getvalue().split() == [
        "added",
        *target,
        "design_bot",
        "disabled",
        *target,
    ]
