"""사람 로그인: 설정 OIDC 제공자 start → callback → 세션, 허용 목록·발급자 판정."""

import runpy
from collections.abc import Generator
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from django.conf import settings
from django.contrib.auth.models import User
from django.core.checks import run_checks
from django.test import Client, override_settings
from sandcorp_kit.auth import outbound
from sandcorp_kit.auth.discovery import clear_discovery_cache
from sandcorp_kit.auth.jwks import clear_jwks_caches
from sandcorp_kit.auth.models import ExternalIdentity
from sandcorp_kit.auth.testing import FakeOidcIssuer

from tests.factories import user_with_sub

pytestmark = pytest.mark.django_db

START = "/kit/auth/social/sandcorp/start/"
CALLBACK = "/kit/auth/social/sandcorp/callback/"
OTHER_ISSUER = "https://other-idp.example.test"


def _fake(issuer: str) -> FakeOidcIssuer:
    config = settings.SANDCORP_KIT["AUTH"]["PROVIDERS"]["sandcorp"]
    return FakeOidcIssuer(
        issuer, config["client_id"], config["client_secret"], id_token_alg="EdDSA"
    )


@pytest.fixture(autouse=True)
def _fresh_caches() -> None:
    clear_discovery_cache()
    clear_jwks_caches()


@pytest.fixture
def issuer() -> Generator[FakeOidcIssuer]:
    fake = _fake(settings.TEST_ISSUER)
    with outbound.use_network(fake.network):
        yield fake


def _sign_in(client: Client, fake: FakeOidcIssuer, sub: str, next_path: str = "/") -> Any:
    started = client.get(START, {"next": next_path})
    assert started.status_code == 302, started.content
    query = fake.authorize(started["Location"], sub=sub)
    return client.get(CALLBACK, query)


def _signed_in(client: Client) -> bool:
    return "_auth_user_id" in client.session


def test_allowed_sub_signs_in_and_reaches_the_page(client: Client, issuer: FakeOidcIssuer) -> None:
    callback = _sign_in(client, issuer, "owner-sub", "/?q=a")
    assert (callback.status_code, callback["Location"]) == (302, "/?q=a")
    assert client.get("/").status_code == 200
    identity = ExternalIdentity.objects.get()
    assert (identity.provider, identity.issuer, identity.provider_sub) == (
        "sandcorp",
        settings.TEST_ISSUER,
        "owner-sub",
    )
    assert not identity.user.has_usable_password()

    # 두 번째 로그인은 같은 계정으로 들어온다.
    again = Client()
    assert _sign_in(again, issuer, "owner-sub").status_code == 302
    assert User.objects.count() == 1


def test_eddsa_id_token_logs_in(client: Client, issuer: FakeOidcIssuer) -> None:
    assert issuer.id_token_alg == "EdDSA"
    assert _sign_in(client, issuer, "owner-sub").status_code == 302
    assert _signed_in(client)
    assert client.get("/").status_code == 200


def test_authorize_request_asks_for_openid_only(client: Client, issuer: FakeOidcIssuer) -> None:
    location = client.get(START, {"next": "/"})["Location"]
    assert location.startswith(issuer.authorize_url + "?")
    assert parse_qs(urlsplit(location).query)["scope"] == ["openid"]


def test_sub_outside_allow_list_gets_no_session(client: Client, issuer: FakeOidcIssuer) -> None:
    callback = _sign_in(client, issuer, "other-sub")
    assert callback.status_code in (401, 403)
    assert not _signed_in(client)
    assert (User.objects.count(), ExternalIdentity.objects.count()) == (0, 0)


def test_empty_allow_list_gets_no_session(client: Client, issuer: FakeOidcIssuer) -> None:
    with override_settings(DESIGN_VAULT_ALLOWED_SUBS=frozenset()):
        assert _sign_in(client, issuer, "owner-sub").status_code in (401, 403)
    assert not _signed_in(client)


def test_removed_sub_cannot_sign_in_again(client: Client, issuer: FakeOidcIssuer) -> None:
    assert _sign_in(client, issuer, "owner-sub").status_code == 302
    with override_settings(DESIGN_VAULT_ALLOWED_SUBS=frozenset({"someone-else"})):
        assert client.get("/").status_code == 403  # 남은 세션
        fresh = Client()
        assert _sign_in(fresh, issuer, "owner-sub").status_code in (401, 403)
        assert not _signed_in(fresh)


def test_provider_with_another_issuer_is_refused(client: Client) -> None:
    """제공자 설정이 허용 목록의 발급자와 어긋나면 같은 `sub` 라도 들이지 않는다."""
    fake = _fake(OTHER_ISSUER)
    auth = settings.SANDCORP_KIT["AUTH"]
    provider = {**auth["PROVIDERS"]["sandcorp"], "issuer": OTHER_ISSUER}
    kit = {**settings.SANDCORP_KIT, "AUTH": {**auth, "PROVIDERS": {"sandcorp": provider}}}
    with override_settings(SANDCORP_KIT=kit), outbound.use_network(fake.network):
        assert _sign_in(client, fake, "owner-sub").status_code in (401, 403)
    assert not _signed_in(client)
    assert User.objects.count() == 0


def test_id_token_from_another_issuer_is_refused(client: Client, issuer: FakeOidcIssuer) -> None:
    issuer.tamper["id_token"] = {"iss": OTHER_ISSUER}
    refused = _sign_in(client, issuer, "owner-sub")
    assert (refused.status_code, refused.json()["reason"]) == (400, "token")
    assert not _signed_in(client)


def test_rs256_setting_refuses_eddsa_token(client: Client, issuer: FakeOidcIssuer) -> None:
    auth = settings.SANDCORP_KIT["AUTH"]
    provider = {**auth["PROVIDERS"]["sandcorp"], "id_token_alg": "RS256"}
    kit = {**settings.SANDCORP_KIT, "AUTH": {**auth, "PROVIDERS": {"sandcorp": provider}}}
    with override_settings(SANDCORP_KIT=kit):
        refused = _sign_in(client, issuer, "owner-sub")
    assert (refused.status_code, refused.json()["reason"]) == (400, "token")
    assert not _signed_in(client)
    assert User.objects.count() == 0


@pytest.mark.parametrize("linked_issuer", ["", OTHER_ISSUER])
def test_identity_of_another_issuer_is_403(client: Client, linked_issuer: str) -> None:
    client.force_login(user_with_sub("owner-sub", issuer=linked_issuer))
    assert client.get("/").status_code == 403


def test_link_intent_is_refused(client: Client, issuer: FakeOidcIssuer) -> None:
    """허용 목록 안 사람이 로그인한 뒤에도 신원 연결은 시작·콜백 모두 거부한다."""
    with override_settings(DESIGN_VAULT_ALLOWED_SUBS=frozenset({"owner-sub", "second-sub"})):
        assert _sign_in(client, issuer, "owner-sub").status_code == 302
        assert client.get(START, {"intent": "link"}).status_code == 400

        with override_settings(ROOT_URLCONF="tests.link_open_urls"):
            started = client.get(START, {"intent": "link"})
        assert started.status_code == 302, started.content
        query = issuer.authorize(started["Location"], sub="second-sub")
        assert client.get(CALLBACK, query).status_code == 400
    assert list(ExternalIdentity.objects.values_list("provider_sub", flat=True)) == ["owner-sub"]


@pytest.mark.parametrize(
    "path",
    [
        "login/",
        "session/",
        "password/",
        "password/reset/",
        "password/reset/confirm/",
        "totp/",
        "social/identities/",
    ],
)
def test_kit_password_and_account_entrances_are_closed(client: Client, path: str) -> None:
    assert client.post(f"/kit/auth/{path}", "{}", "application/json").status_code == 404
    assert client.get(f"/kit/auth/{path}").status_code == 404


@pytest.mark.parametrize("next_url", ["https://outside.example.test/x", "//outside.example.test/x"])
def test_external_next_is_dropped(client: Client, issuer: FakeOidcIssuer, next_url: str) -> None:
    """키트 동작 확인 — 바깥 `next` 는 버린다. 로그인은 되고 어디로도 보내지 않는다."""
    callback = _sign_in(client, issuer, "owner-sub", next_url)
    assert callback.status_code == 200
    assert not callback.has_header("Location")
    assert _signed_in(client)


def test_login_page_has_one_link_to_start(client: Client) -> None:
    page = client.get("/login", {"next": "/designs/a?x=1&y=2"}).content.decode()
    assert page.count("<a class=") == 1
    assert f'href="{START}?next=%2Fdesigns%2Fa%3Fx%3D1%26y%3D2"' in page
    assert "<form" not in page and "<input" not in page
    assert f'href="{START}?next=%2F"' in client.get("/login").content.decode()


def test_unconfigured_login_shows_empty_state(client: Client) -> None:
    auth = {**settings.SANDCORP_KIT["AUTH"], "PROVIDERS": {}}
    with override_settings(SANDCORP_KIT={**settings.SANDCORP_KIT, "AUTH": auth}):
        assert client.get("/")["Location"] == "/login?next=/"
        page = client.get("/login").content.decode()
    assert "사용할 수 있는 로그인 수단이 없습니다." in page
    assert START not in page


# ── 운영 설정 ────────────────────────────────────────────────────────────────

_SETTINGS = settings.BASE_DIR / "config" / "settings.py"
_ENV = {
    "OIDC_ISSUER": "https://idp.example.test",
    "OIDC_CLIENT_ID": "example-client",
    "OIDC_CLIENT_SECRET": "test-only-client-secret",
    "OIDC_REDIRECT_URI": "https://vault.example.test/kit/auth/social/sandcorp/callback/",
    "KIT_ENCRYPTION_KEY": "test-only-key-encryption-key",
}


def _production(monkeypatch: pytest.MonkeyPatch, env: dict[str, str]) -> dict[str, Any]:
    for name in [*_ENV, "DESIGN_VAULT_LOGIN_PROVIDER", "OIDC_ID_TOKEN_ALG"]:
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    kit: dict[str, Any] = runpy.run_path(str(_SETTINGS))["SANDCORP_KIT"]
    return kit


def _auth_errors(kit: dict[str, Any]) -> list[str]:
    with override_settings(SANDCORP_KIT=kit):
        return [str(m.id) for m in run_checks() if str(m.id).startswith("kit_auth.E")]


def test_env_declares_one_provider_that_passes_kit_checks(monkeypatch: pytest.MonkeyPatch) -> None:
    kit = _production(monkeypatch, _ENV)
    assert kit["AUTH"]["PROVIDERS"] == {
        "sandcorp": {
            "type": "oidc",
            "issuer": _ENV["OIDC_ISSUER"],
            "client_id": _ENV["OIDC_CLIENT_ID"],
            "client_secret": _ENV["OIDC_CLIENT_SECRET"],
            "redirect_uri": _ENV["OIDC_REDIRECT_URI"],
            "scope": "openid",
            "id_token_alg": "EdDSA",
        }
    }
    assert kit["AUTH"]["ALLOW_SOCIAL_LOGIN"] == "vault.access.allow_social_login"
    assert kit["AUTH"]["ON_FIRST_SOCIAL_LOGIN"] == "vault.access.create_account"
    assert _auth_errors(kit) == []
    # 검사가 실제로 이 설정을 본다.
    plain_http = _production(monkeypatch, {**_ENV, "OIDC_ISSUER": "http://idp.example.test"})
    assert _auth_errors(plain_http) == ["kit_auth.E010"]


def test_id_token_alg_env_is_checked_by_the_kit(monkeypatch: pytest.MonkeyPatch) -> None:
    rs256 = _production(monkeypatch, {**_ENV, "OIDC_ID_TOKEN_ALG": "RS256"})
    assert rs256["AUTH"]["PROVIDERS"]["sandcorp"]["id_token_alg"] == "RS256"
    assert _auth_errors(rs256) == []
    unknown = _production(monkeypatch, {**_ENV, "OIDC_ID_TOKEN_ALG": "HS256"})
    assert _auth_errors(unknown) == ["kit_auth.E010"]


@pytest.mark.parametrize("missing", ["OIDC_ISSUER", "OIDC_CLIENT_ID", "OIDC_CLIENT_SECRET"])
def test_incomplete_env_declares_no_provider(monkeypatch: pytest.MonkeyPatch, missing: str) -> None:
    kit = _production(monkeypatch, {k: v for k, v in _ENV.items() if k != missing})
    assert kit["AUTH"]["PROVIDERS"] == {}
