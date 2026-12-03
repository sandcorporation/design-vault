"""보호 자원 메타데이터 — MCP 클라이언트가 여기서 `/authorize` 에 청할 scope 를 고른다."""

import pytest
from django.conf import settings
from django.test import Client

from config.settings import trusted_issuer

PATH = "/.well-known/oauth-protected-resource/mcp"


@pytest.mark.parametrize("path", [PATH, PATH + "/"])
def test_protected_resource_metadata_is_exactly_this_body(path: str, client: Client) -> None:
    response = client.get(path, secure=True)

    assert response.status_code == 200
    # 발급자가 아는 바깥 이름이다. 키트 이름(`design.read`)을 청하면 인가 서버가 거부한다.
    assert response.json() == {
        "resource": settings.MCP_RESOURCE_URL,
        "authorization_servers": [settings.TEST_ISSUER],
        "bearer_methods_supported": ["header"],
        "scopes_supported": ["design:read", "design:write"],
    }


def test_advertised_scopes_are_scope_map_keys() -> None:
    entry = trusted_issuer("https://idp.example.test", "https://idp.example.test/jwks", "aud")
    assert entry["scopes_supported"] == list(entry["scope_map"])


def test_protected_resource_metadata_stays_get_only(client: Client) -> None:
    response = client.post(PATH, secure=True)
    assert (response.status_code, response["Allow"]) == (405, "GET")
