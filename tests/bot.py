"""가짜 디자인 봇 — 토큰을 받아 `/mcp` 를 부르고 서명 PUT 으로 올린다."""

import hashlib
import io
import json
from typing import Any

from django.test import Client
from PIL import Image
from sandcorp_kit.auth.testing import FakeIssuer

from tests.designs import valid_design
from tests.factories import bot_client

ALL_SCOPES = "design:read design:write"


def image_bytes(width: int = 4, height: int = 4, image_format: str = "PNG") -> bytes:
    buffer = io.BytesIO()
    Image.new("1", (width, height)).save(buffer, image_format)
    return buffer.getvalue()


class Bot:
    def __init__(
        self,
        idp: FakeIssuer,
        client_id: str = "design-bot",
        scope: str = ALL_SCOPES,
        role: str | None = "design_bot",
    ):
        self.idp, self.client_id, self.scope = idp, client_id, scope
        self.client = Client()
        if role is not None:
            bot_client(client_id, role)

    def token(self) -> str:
        return self.idp.token(self.client_id, scope=self.scope, client_id=self.client_id, typ="JWT")

    def rpc(self, tool: str, arguments: dict[str, Any]) -> Any:
        # 시계를 옮기는 시험이 있어 토큰은 부를 때마다 받는다(봇도 깨어날 때마다 받는다).
        token = self.token()
        body = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": tool, "arguments": arguments},
        }
        return self.client.post(
            "/mcp",
            data=json.dumps(body, ensure_ascii=False).encode(),
            content_type="application/json",
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/json, text/event-stream",
            },
            secure=True,
        )

    def ok(self, tool: str, **arguments: object) -> Any:
        body = self.rpc(tool, arguments).json()
        assert "result" in body, body
        result = body["result"]
        assert not result["isError"], result["structuredContent"]
        return result["structuredContent"]

    def error(self, tool: str, **arguments: object) -> Any:
        result = self.rpc(tool, arguments).json()["result"]
        assert result["isError"], result
        return result["structuredContent"]

    def refused(self, tool: str, **arguments: object) -> str:
        return str(self.error(tool, **arguments)["error"])

    def begin(
        self,
        claim_id: str,
        data: bytes,
        *,
        kind: str = "example",
        viewport: str = "desktop",
        page: int = 0,
        content_type: str = "image/png",
        size: int | None = None,
    ) -> dict[str, Any]:
        return {
            "claim_id": claim_id,
            "kind": kind,
            "viewport": viewport,
            "page": page,
            "content_type": content_type,
            "size": len(data) if size is None else size,
            "sha256": hashlib.sha256(data).hexdigest(),
        }

    def put(self, upload: dict[str, Any], data: bytes) -> int:
        response = self.client.put(
            upload["url"],
            data=data,
            content_type=upload["headers"]["Content-Type"],
            secure=True,
        )
        return int(response.status_code)

    def upload(self, claim_id: str, data: bytes | None = None, **options: Any) -> int:
        data = image_bytes() if data is None else data
        begun = self.ok("upload_screenshot", **self.begin(claim_id, data, **options))
        assert self.put(begun["upload"], data) == 200
        self.ok("complete_screenshot", claim_id=claim_id, id=begun["id"])
        return int(begun["id"])

    def shots(self, claim_id: str, kinds: tuple[str, ...] = ("original", "example")) -> list[int]:
        return [
            self.upload(claim_id, kind=kind, viewport=viewport)
            for kind in kinds
            for viewport in ("desktop", "mobile")
        ]

    def design(self, claim_id: str, **changes: object) -> dict[str, Any]:
        design = valid_design()
        design["screenshots"] = self.shots(claim_id)
        design.update(changes)
        return design


class Human(Bot):
    """사람 토큰으로 부른다: `sub` 가 `client_id` 와 다르다. `claims` 로 클레임을 바꾼다."""

    def __init__(
        self, idp: FakeIssuer, sub: str = "owner-sub", scope: str = ALL_SCOPES, **claims: Any
    ):
        super().__init__(idp, client_id="mcp-client", scope=scope, role=None)
        self.sub, self.claims = sub, claims

    def token(self) -> str:
        return self.idp.token(
            self.sub, scope=self.scope, client_id=self.client_id, typ="JWT", **self.claims
        )
