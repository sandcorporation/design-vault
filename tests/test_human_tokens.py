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
from sandcorp_kit.core.models import Membership
from sandcorp_kit.perm.models import RoleAssignment

from tests.bot import Bot, Human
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


def test_human_token_posing_as_registered_bot_is_403(
    bot: Bot, idp: FakeIssuer, clock: FixedClock
) -> None:
    """`sub` 만 `client:` 꼴이고 `client_id` 가 다르면 사람 토큰이다 — 봇 등록을 빌리지 못한다."""
    _assert_forbidden(Human(idp, sub=f"client:{bot.client_id}"), _request())
    assert not AuditEvent.objects.filter(action="mcp.tool.called").exists()
    refused = AuditEvent.objects.filter(action="auth.federated.refused")
    assert {row.meta["reason"] for row in refused} == {"not_allowed"}
    _assert_no_rows()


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


def _assert_no_rows() -> None:
    assert not User.objects.exists() and not FederatedSubject.objects.exists()
    assert not Membership.objects.exists() and not RoleAssignment.objects.exists()


@pytest.mark.parametrize("scope", ["", "openid profile", "design:admin"])
def test_allowed_human_without_design_scope_is_403_and_creates_nothing(
    scope: str, idp: FakeIssuer, clock: FixedClock
) -> None:
    _assert_forbidden(Human(idp, scope=scope), _request())
    _assert_no_rows()


def test_connected_human_without_design_scope_is_403(idp: FakeIssuer, clock: FixedClock) -> None:
    Human(idp).ok("list_requests")
    _assert_forbidden(Human(idp, scope="openid"), _request())


def test_first_connection_refuses_outsider_even_without_per_request_hook(
    idp: FakeIssuer, clock: FixedClock, settings: Any
) -> None:
    """요청마다 훅 설정이 빠져도 첫 연결 훅은 같은 판정으로 닫는다."""
    auth = {**settings.SANDCORP_KIT["AUTH"], "ALLOW_FEDERATED_USER": ""}
    settings.SANDCORP_KIT = {**settings.SANDCORP_KIT, "AUTH": auth}
    response = Human(idp, sub="stranger-sub").rpc("list_requests", {})
    assert response.status_code == 401
    _assert_no_rows()


def test_design_human_role_holds_only_design_read_and_write(
    idp: FakeIssuer, clock: FixedClock
) -> None:
    Human(idp).ok("list_requests")
    rows = RoleAssignment.objects.values_list("role__key", "role__scopes")
    assert [(key, sorted(scopes)) for key, scopes in rows] == [
        ("design_human", ["design.read", "design.write"])
    ]


def test_machine_token_is_not_asked_by_human_rule(bot: Bot, idp: FakeIssuer, settings: Any) -> None:
    settings.DESIGN_VAULT_ALLOWED_SUBS = frozenset()
    bot.ok("list_requests")


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer not-a-token"}])
def test_401_challenge_names_outside_scopes(
    headers: dict[str, str], client: Client, idp: FakeIssuer
) -> None:
    response = client.post(
        "/mcp", "{}", content_type="application/json", headers=headers, secure=True
    )
    assert response.status_code == 401
    assert 'scope="design:read design:write"' in response["WWW-Authenticate"]


def test_403_never_carries_inside_scope_names(idp: FakeIssuer, clock: FixedClock) -> None:
    made = _request()
    short = Human(idp, scope="design:read").rpc("claim_request", {"id": made})
    assert short.status_code == 403
    challenge = short["WWW-Authenticate"]
    assert 'scope="design:write"' in challenge and "design." not in challenge
    assert short.json()["error"]["data"]["scope"] == "design:write"
    assert "design." not in short.content.decode()
    for human in (Human(idp, sub="stranger-sub"), Human(idp, scope="openid")):
        refused = human.rpc("list_requests", {})
        assert refused.status_code == 403
        assert "design." not in str(refused.headers) + refused.content.decode()


def test_allowed_human_with_read_scope_cannot_write(idp: FakeIssuer, clock: FixedClock) -> None:
    reader, made = Human(idp, scope="design:read"), _request()
    assert reader.ok("list_requests")["requests"]
    response = reader.rpc("claim_request", {"id": made})
    assert response.status_code == 403
    assert response.json()["error"]["message"] == "insufficient_scope"
    assert DesignRequest.objects.get(pk=made).status == "queued"
