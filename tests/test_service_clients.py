"""디자인 봇 등록은 키트 서비스 클라이언트 — 등록하면 `/mcp` 가 열리고 끄면 닫힌다."""

from io import StringIO
from typing import Any

import pytest
from django.core.management import call_command
from django.test import Client
from sandcorp_kit.auth.testing import FakeIssuer
from sandcorp_kit.core.clock import FixedClock
from sandcorp_kit.core.context import default_tenant

from tests.bot import ALL_SCOPES, Bot
from tests.factories import bot_client, disable_bot_client, user_with_sub
from vault.models import DesignRequest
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
    response = reader.rpc("claim_request", {"id": made})
    assert response.status_code == 403
    assert response["WWW-Authenticate"].startswith(
        'Bearer error="insufficient_scope", scope="design.write"'
    )
    assert response.json()["error"] == {
        "code": -32003,
        "message": "insufficient_scope",
        "data": {"error": "insufficient_scope", "scope": "design.write"},
    }
    assert DesignRequest.objects.get(pk=made).status == "queued"


def test_human_token_on_mcp_is_401(client: Client, idp: FakeIssuer, clock: FixedClock) -> None:
    """허용 목록의 사람이라도 세션 쿠키·사람 토큰으로는 `/mcp` 쓰기 도구를 부르지 못한다."""
    made = _request()
    client.force_login(user_with_sub("owner-sub"))
    call = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": "claim_request", "arguments": {"id": made}},
    }
    session_only = client.post(
        "/mcp",
        call,
        content_type="application/json",
        headers={"Accept": "application/json, text/event-stream"},
        secure=True,
    )
    assert (session_only.status_code, session_only.json()["error"]) == (401, "unauthenticated")

    # 로그인 클라이언트가 받은 사람 토큰: `sub` 가 `client_id` 와 다르다.
    token = idp.token("owner-sub", scope=ALL_SCOPES, client_id="test-client", typ="JWT")
    with_token = Client().post(
        "/mcp",
        call,
        content_type="application/json",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/json, text/event-stream",
        },
        secure=True,
    )
    assert (with_token.status_code, with_token.json()["error"]) == (401, "invalid_token")
    assert DesignRequest.objects.get(pk=made).status == "queued"


def test_documented_commands(idp: FakeIssuer, clock: FixedClock) -> None:
    """`docs/operations.md` 의 등록·끄기 명령 그대로."""
    bot = Bot(idp, client_id="from-command", role=None)
    target = [idp.iss, bot.client_id]
    out = StringIO()
    call_command(
        "kit_clients", "federated", "add", *target, "design_bot", "--name", "예시 봇", stdout=out
    )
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


def _mcp(token: str, tool: str, arguments: dict[str, object], **headers: str) -> Any:
    return Client().post(
        "/mcp",
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": tool, "arguments": arguments},
        },
        content_type="application/json",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/json, text/event-stream",
            **headers,
        },
        secure=True,
    )


def test_machine_token_with_client_prefix_sub_can_write(idp: FakeIssuer, clock: FixedClock) -> None:
    """`sub` = `client:<client_id>` 인 기계 토큰. 등록은 접두어 없는 client_id."""
    made = _request()
    bot_client("design-bot")
    token = idp.token(
        "client:design-bot", scope=ALL_SCOPES, client_id="design-bot", typ="JWT", acct="machine"
    )
    response = _mcp(token, "claim_request", {"id": made}, **{"X-Tenant": default_tenant().slug})
    assert response.status_code == 200, response.json()
    result = response.json()["result"]
    assert not result["isError"], result
    assert result["structuredContent"]["claim_id"]
    assert DesignRequest.objects.get(pk=made).status == "running"


def test_prefix_spoof_human_token_is_401(idp: FakeIssuer, clock: FixedClock) -> None:
    """`client:` 뒤가 `client_id` 와 다르면 사람 토큰 — 등록한 클라이언트를 빌리지 못한다."""
    made = _request()
    bot_client("design-bot")
    token = idp.token("client:design-bot", scope=ALL_SCOPES, client_id="test-client", typ="JWT")
    response = _mcp(token, "claim_request", {"id": made})
    assert (response.status_code, response.json()["error"]) == (401, "invalid_token")
    assert DesignRequest.objects.get(pk=made).status == "queued"
