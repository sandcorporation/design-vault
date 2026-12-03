"""사람 토큰의 `/mcp` — 허용 목록의 대표만. 회원(`acct`)과 목록 밖은 403, 못 믿는 토큰은 401."""

import json
from typing import Any

import pytest
from django.contrib.auth.models import User
from django.test import Client
from sandcorp_kit.audit.models import AuditEvent
from sandcorp_kit.auth.models import FederatedSubject
from sandcorp_kit.auth.social import SocialProfile
from sandcorp_kit.auth.testing import FakeIssuer
from sandcorp_kit.core.clock import FixedClock

from tests.bot import Human
from vault.access import create_account
from vault.models import DesignRequest
from vault.requests import create_request

pytestmark = pytest.mark.django_db

MEMBER_SUB = "m_01ARZ3NDEKTSV4RRFFQ69G5FAV"


def _request() -> int:
    return create_request("https://public.example.test/", source_type="url").pk


def _assert_forbidden(human: Human, made: int) -> None:
    for tool, arguments in (("list_requests", {}), ("claim_request", {"id": made})):
        response = human.rpc(tool, arguments)
        assert (response.status_code, response.json()["error"]) == (403, "forbidden")
    assert DesignRequest.objects.get(pk=made).status == "queued"


def _tool_actors(tool: str) -> list[tuple[str, str]]:
    rows = AuditEvent.objects.filter(action="mcp.tool.called", target_id=tool)
    return list(rows.values_list("actor_sub", "actor_kind"))


def test_human_token_outside_allowlist_is_403(idp: FakeIssuer, clock: FixedClock) -> None:
    _assert_forbidden(Human(idp, sub="stranger-sub"), _request())
    assert not User.objects.exists() and not FederatedSubject.objects.exists()


@pytest.mark.parametrize("sub", [MEMBER_SUB, "owner-sub"])
def test_member_token_is_403(sub: str, idp: FakeIssuer, clock: FixedClock, settings: Any) -> None:
    """회원 표지(`acct`)가 있으면 허용 목록에 있어도 거부한다."""
    settings.DESIGN_VAULT_ALLOWED_SUBS = frozenset({"owner-sub", MEMBER_SUB})
    _assert_forbidden(Human(idp, sub=sub, acct="member"), _request())
    assert not User.objects.exists()


def test_member_token_after_owner_connected_is_403(idp: FakeIssuer, clock: FixedClock) -> None:
    Human(idp).ok("list_requests")
    _assert_forbidden(Human(idp, acct="member"), _request())


def test_empty_allowlist_refuses_every_human(
    idp: FakeIssuer, clock: FixedClock, settings: Any
) -> None:
    settings.DESIGN_VAULT_ALLOWED_SUBS = frozenset()
    _assert_forbidden(Human(idp), _request())


def test_sub_removed_from_allowlist_is_403_on_next_call(
    idp: FakeIssuer, clock: FixedClock, settings: Any
) -> None:
    human, made = Human(idp), _request()
    human.ok("list_requests")
    settings.DESIGN_VAULT_ALLOWED_SUBS = frozenset({"other-sub"})
    _assert_forbidden(human, made)


@pytest.mark.parametrize(
    "claims",
    [{"aud": "https://other.example.test/mcp"}, {"exp": 1}, {"iss": "https://evil.example.test"}],
)
def test_untrusted_human_token_is_401(
    claims: dict[str, Any], idp: FakeIssuer, clock: FixedClock
) -> None:
    response = Human(idp, **claims).rpc("list_requests", {})
    assert (response.status_code, response.json()["error"]) == (401, "invalid_token")


def test_session_cookie_without_token_is_401(client: Client, idp: FakeIssuer) -> None:
    user = create_account(SocialProfile("sandcorp", "owner-sub", issuer=idp.iss))
    assert user is not None
    client.force_login(user)
    call = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    response = client.post(
        "/mcp",
        json.dumps(call),
        content_type="application/json",
        headers={"Accept": "application/json, text/event-stream"},
        secure=True,
    )
    assert (response.status_code, response.json()["error"]) == (401, "unauthenticated")


def test_allowed_human_lists_claims_and_submits_as_own_sub(
    idp: FakeIssuer, clock: FixedClock
) -> None:
    human, made = Human(idp), _request()
    assert human.ok("list_requests")["requests"]
    claim_id = human.ok("claim_request", id=made)["claim_id"]
    human.ok("submit_design", claim_id=claim_id, design=human.design(claim_id))
    assert DesignRequest.objects.get(pk=made).status == "ready"
    assert _tool_actors("claim_request") == [("owner-sub", "user")]
    assert _tool_actors("submit_design") == [("owner-sub", "user")]


def test_human_token_reuses_web_login_account(idp: FakeIssuer, clock: FixedClock) -> None:
    web = create_account(SocialProfile("sandcorp", "owner-sub", issuer=idp.iss))
    Human(idp).ok("list_requests")
    assert [row.user for row in FederatedSubject.objects.all()] == [web]


def test_allowed_human_with_read_scope_cannot_write(idp: FakeIssuer, clock: FixedClock) -> None:
    reader, made = Human(idp, scope="design:read"), _request()
    assert reader.ok("list_requests")["requests"]
    response = reader.rpc("claim_request", {"id": made})
    assert response.status_code == 403
    assert response.json()["error"]["message"] == "insufficient_scope"
    assert DesignRequest.objects.get(pk=made).status == "queued"
