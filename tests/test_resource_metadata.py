"""보호 자원 메타데이터 — MCP 클라이언트가 여기서 `/authorize` 에 청할 scope 를 고른다."""

from django.conf import settings
from django.test import Client

from config.settings import trusted_issuer

PATH = "/.well-known/oauth-protected-resource/mcp"


def test_protected_resource_metadata_lists_scopes(client: Client) -> None:
    body = client.get(PATH, secure=True).json()

    # 발급자가 아는 바깥 이름이다. 키트 이름(`design.read`)을 청하면 인가 서버가 거부한다.
    assert body["scopes_supported"] == ["design:read", "design:write"]
    assert body["resource"] == settings.MCP_RESOURCE_URL
    assert body["authorization_servers"] == [settings.TEST_ISSUER]


def test_trailing_slash_metadata_lists_scopes(client: Client) -> None:
    response = client.get(PATH + "/", secure=True)
    assert response.status_code == 200
    assert response.json()["scopes_supported"] == ["design:read", "design:write"]


def test_advertised_scopes_are_scope_map_keys() -> None:
    entry = trusted_issuer("https://idp.example.test", "https://idp.example.test/jwks", "aud")
    assert entry["scopes_supported"] == list(entry["scope_map"])


def test_protected_resource_metadata_stays_get_only(client: Client) -> None:
    response = client.post(PATH, secure=True)
    assert (response.status_code, response["Allow"]) == (405, "GET")
