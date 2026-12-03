"""시험 설정. 값은 모두 가짜다."""

from config.settings import *

DEBUG = False
SECRET_KEY = "test-only-secret-key-not-used-anywhere-else-0123456789"
ALLOWED_HOSTS = ["testserver"]
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

DESIGN_VAULT_ALLOWED_SUBS = frozenset({"owner-sub"})
DESIGN_VAULT_LOGIN_PROVIDER = "sandcorp"

TEST_ISSUER = "https://idp.example.test"
DESIGN_VAULT_OIDC_ISSUER = TEST_ISSUER
MCP_RESOURCE_URL = "https://vault.example.test/mcp"

SANDCORP_KIT = {
    **SANDCORP_KIT,
    "TESTING": True,
    "AUTH": {
        # 로그인 훅·모드·보호 경로는 운영 설정 그대로 시험한다.
        **SANDCORP_KIT["AUTH"],
        "KEY_ENCRYPTION_KEY": "test-only-key-encryption-key",
        "RESOURCES": [MCP_RESOURCE_URL],
        "PROVIDERS": {
            "sandcorp": {
                "type": "oidc",
                "issuer": TEST_ISSUER,
                "client_id": "test-client",
                "client_secret": "test-only-client-secret",
                "scope": "openid",
                "id_token_alg": "EdDSA",
            }
        },
        "TRUSTED_ISSUERS": [
            {
                "iss": TEST_ISSUER,
                "jwks_uri": f"{TEST_ISSUER}/.well-known/jwks.json",
                "audience": MCP_RESOURCE_URL,
                "typ": ["JWT", "at+jwt"],
                "scope_map": {"design:read": "design.read", "design:write": "design.write"},
            }
        ],
    },
    "MCP": {
        "RESOURCE": MCP_RESOURCE_URL,
        "ALLOWED_ORIGINS": [],
        "SERVER_NAME": "design-vault",
        "SERVER_VERSION": "0.1.0",
        # 감사에 값을 남기는 인자. 그 밖(claim_id·design·reason 등)은 길이만 남는다.
        "AUDIT_ARGS": {
            "*": [
                "id",
                "status",
                "kind",
                "viewport",
                "page",
                "content_type",
                "size",
                "slug",
                "version",
                "track",
            ]
        },
    },
    "OUTBOUND": {"ALLOW": []},
    # 저장소 바인딩 없음 → 시험에서는 메모리 fake.
    "SLOTS": {},
    "ADAPTERS": {},
}
DESIGNER_WEBHOOK_URL = "https://hooks.example.test/designer/test-hook"

# 정적 파일은 없다. 시험의 live_server 가 문자열 값을 요구한다.
STATIC_URL = "/static/"
