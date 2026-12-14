"""`/mcp` 의 Origin 허용 목록 — 운영 설정이 만든 값으로 실제 요청을 보낸다."""

import runpy

import pytest
from django.conf import settings
from django.test import Client, override_settings

from tests.bot import Bot

pytestmark = pytest.mark.django_db


def _production_origins(monkeypatch: pytest.MonkeyPatch, extra: str) -> list[str]:
    """운영 설정이 `MCP_ALLOWED_ORIGINS` 에서 만든 `SANDCORP_KIT["MCP"]["ALLOWED_ORIGINS"]`."""
    monkeypatch.setenv("MCP_ALLOWED_ORIGINS", extra)
    kit = runpy.run_path(str(settings.BASE_DIR / "config" / "settings.py"))["SANDCORP_KIT"]
    origins: list[str] = kit["MCP"]["ALLOWED_ORIGINS"]
    return origins


@pytest.mark.parametrize(
    ("extra", "origin", "status"),
    [
        ("", "https://claude.ai", 200),
        ("https://other.example.test", "https://other.example.test", 200),
        ("https://other.example.test", "https://claude.ai", 200),
        ("https://other.example.test", "https://evil.example.test", 403),
    ],
)
def test_mcp_origin(
    bot: Bot, monkeypatch: pytest.MonkeyPatch, extra: str, origin: str, status: int
) -> None:
    mcp = {
        **settings.SANDCORP_KIT["MCP"],
        "ALLOWED_ORIGINS": _production_origins(monkeypatch, extra),
    }
    bot.client = Client(headers={"origin": origin})
    with override_settings(SANDCORP_KIT={**settings.SANDCORP_KIT, "MCP": mcp}):
        response = bot.rpc("list_requests", {})
    assert response.status_code == status, response.content
    if status == 403:
        assert response.json()["error"] == "origin_forbidden"
