"""설정. 운영 값은 모두 환경 변수로 받는다(키 목록은 `.env.example`)."""

from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from django.utils.csp import CSP

from config import env

BASE_DIR = Path(__file__).resolve().parent.parent

DEBUG = env.flag("DJANGO_DEBUG")
SECRET_KEY = env.text("DJANGO_SECRET_KEY")
ALLOWED_HOSTS = env.items("DJANGO_ALLOWED_HOSTS")
CSRF_TRUSTED_ORIGINS = env.items("DJANGO_CSRF_TRUSTED_ORIGINS")
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
SECURE_HSTS_SECONDS = int(env.text("SECURE_HSTS_SECONDS", "0"))

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "sandcorp_kit.core",
    "sandcorp_kit.audit",
    "sandcorp_kit.perm",
    "sandcorp_kit.auth",
    "sandcorp_kit.mcp",
    "sandcorp_kit.jobs",
    "sandcorp_kit.storage",
    "vault",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.csp.ContentSecurityPolicyMiddleware",
    "sandcorp_kit.auth.middleware.CredentialBoundary",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "sandcorp_kit.audit.middleware.AuditMiddleware",
    "sandcorp_kit.auth.resource.BearerMiddleware",
    "sandcorp_kit.core.middleware.TenantMiddleware",
    "sandcorp_kit.perm.effective.ScopeMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.template.context_processors.csp",
            ]
        },
    }
]
# 예시 HTML 의 `iframe srcdoc` 은 이 정책을 물려받는다. 앞의 네 줄이 예시가 불러올 수 있는 전부다.
SECURE_CSP = {
    "default-src": [CSP.NONE],
    "style-src": [CSP.UNSAFE_INLINE, "https://fonts.googleapis.com"],
    "img-src": ["data:", CSP.SELF],
    "font-src": ["data:", "https://fonts.gstatic.com"],
    "script-src": [CSP.NONCE],
    "form-action": [CSP.SELF],
    "base-uri": [CSP.NONE],
    "frame-ancestors": [CSP.NONE],
}

# 부분 유일 인덱스를 쓰므로 PostgreSQL 만 지원한다.
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env.text("DB_NAME", "design_vault"),
        "USER": env.text("DB_USER", "design_vault"),
        "PASSWORD": env.text("DB_PASSWORD"),
        "HOST": env.text("DB_HOST", "127.0.0.1"),
        "PORT": env.text("DB_PORT", "5432"),
    }
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
USE_TZ = True
TIME_ZONE = "Asia/Seoul"
LANGUAGE_CODE = "ko-kr"
DATA_UPLOAD_MAX_MEMORY_SIZE = 2 * 1024 * 1024

# 메일은 보내지 않는다. 키트 가드를 거치는 배선만 둔다.
EMAIL_BACKEND = "sandcorp_kit.core.mail.GuardedBackend"

# ── 사람 접근 ────────────────────────────────────────────────────────────────
# 허용 목록: 로그인 제공자의 계정 식별자(`sub`). 화면 로그인과 `/mcp` 의 사람 토큰이 함께 쓴다.
# 비어 있으면 아무도 못 들어간다.
DESIGN_VAULT_ALLOWED_SUBS = frozenset(env.items("DESIGN_VAULT_ALLOWED_SUBS"))
DESIGN_VAULT_LOGIN_PROVIDER = env.text("DESIGN_VAULT_LOGIN_PROVIDER", "sandcorp")
LOGIN_URL = "/login"

DESIGNER_WEBHOOK_URL = env.text("DESIGNER_WEBHOOK_URL", "")

# ── 키트 ────────────────────────────────────────────────────────────────────
MCP_RESOURCE_URL = env.text("MCP_RESOURCE_URL", "http://localhost:8000/mcp")
DESIGN_VAULT_OIDC_ISSUER = env.text("OIDC_ISSUER")


def trusted_issuer(iss: str, jwks_uri: str, audience: str) -> dict[str, Any]:
    """바깥 발급자 하나. 시험 설정도 이 함수로 만든다."""
    # 바깥 스코프 이름(`design:read`) → 키트 스코프 문법(`design.read`).
    scope_map = {"design:read": "design.read", "design:write": "design.write"}
    return {
        "iss": iss,
        "jwks_uri": jwks_uri,
        "audience": audience,
        "typ": ["JWT", "at+jwt"],
        "scope_map": scope_map,
        # 보호 자원 메타데이터·401 챌린지가 알리는 이름. 발급자가 아는 바깥 이름이어야 한다.
        "scopes_supported": list(scope_map),
    }


_TRUSTED_ISSUERS = (
    [trusted_issuer(DESIGN_VAULT_OIDC_ISSUER, env.text("OIDC_JWKS_URI"), MCP_RESOURCE_URL)]
    if DESIGN_VAULT_OIDC_ISSUER
    else []
)

# 사람 로그인 제공자 하나. 셋 중 하나라도 비면 로그인 수단이 없다. `redirect_uri` 가 비면 요청
# 주소로 만든다.
_OIDC_CLIENT_ID = env.text("OIDC_CLIENT_ID")
_OIDC_CLIENT_SECRET = env.text("OIDC_CLIENT_SECRET")
_LOGIN_PROVIDERS = (
    {
        DESIGN_VAULT_LOGIN_PROVIDER: {
            "type": "oidc",
            "issuer": DESIGN_VAULT_OIDC_ISSUER,
            "client_id": _OIDC_CLIENT_ID,
            "client_secret": _OIDC_CLIENT_SECRET,
            "redirect_uri": env.text("OIDC_REDIRECT_URI"),
            "scope": "openid",
            "id_token_alg": env.text("OIDC_ID_TOKEN_ALG", default="EdDSA"),
        }
    }
    if DESIGN_VAULT_OIDC_ISSUER and _OIDC_CLIENT_ID and _OIDC_CLIENT_SECRET
    else {}
)

_STORAGE_BACKEND = env.text("STORAGE_BACKEND", "local")
_STORAGE_OPTIONS = (
    {
        "BUCKET": env.text("S3_BUCKET"),
        "REGION": env.text("S3_REGION"),
        "ACCESS_KEY_ID": env.text("S3_ACCESS_KEY_ID"),
        "SECRET_ACCESS_KEY": env.text("S3_SECRET_ACCESS_KEY"),
        "ENDPOINT_URL": env.text("S3_ENDPOINT_URL"),
    }
    if _STORAGE_BACKEND == "s3"
    else {"ROOT": env.text("STORAGE_LOCAL_ROOT", str(BASE_DIR / "var" / "storage"))}
)

# local 저장소 서명 주소의 origin. 키트는 https 만 받으므로 http(로컬)면 상대 주소로 둔다.
_RESOURCE = urlsplit(MCP_RESOURCE_URL)
_PUBLIC_BASE_URL = f"https://{_RESOURCE.netloc}" if _RESOURCE.scheme == "https" else ""

SANDCORP_KIT: dict[str, Any] = {
    "TENANCY": "single",
    "EMAIL_BACKEND": "django.core.mail.backends.dummy.EmailBackend",
    "AUDIT": {"TRUSTED_PROXIES": env.items("TRUSTED_PROXIES")},
    "AUTH": {
        "MODES": ["session", "resource_server"],
        "KEY_ENCRYPTION_KEY": env.text("KIT_ENCRYPTION_KEY"),
        "PROTECTED_PATHS": ["/mcp"],
        "TRUSTED_ISSUERS": _TRUSTED_ISSUERS,
        "RESOURCES": [MCP_RESOURCE_URL],
        "LOGIN_URL": LOGIN_URL,
        "PROVIDERS": _LOGIN_PROVIDERS,
        "ALLOW_SOCIAL_LOGIN": "vault.access.allow_social_login",
        "ON_FIRST_SOCIAL_LOGIN": "vault.access.create_account",
        "ALLOW_FEDERATED_USER": "vault.access.allow_human_token",
        "ON_FIRST_FEDERATED_LOGIN": "vault.access.first_human_token",
    },
    "MCP": {
        "RESOURCE": MCP_RESOURCE_URL,
        # claude.ai 커넥터가 보내는 Origin 은 늘 허용한다. 토큰 검사는 그대로다.
        "ALLOWED_ORIGINS": ["https://claude.ai", *env.items("MCP_ALLOWED_ORIGINS")],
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
    "PERM": {
        "ROLES": {
            # 사람 없는 클라이언트(디자인 봇)에 배정하는 역할.
            "design_bot": {"name": "디자인 봇", "scopes": ["design.read", "design.write"]},
            "design_reader": {"name": "디자인 읽기", "scopes": ["design.read"]},
            # 허용 목록의 사람이 `/mcp` 를 처음 부를 때 배정한다.
            "design_human": {"name": "허용된 사람", "scopes": ["design.read", "design.write"]},
        }
    },
    "OUTBOUND": {"ALLOW": env.items("OUTBOUND_ALLOW")},
    "STORAGE": {"PUBLIC_BASE_URL": _PUBLIC_BASE_URL},
    # 백업 작업이 상태를 적는 파일과 목적지. 비어 있으면 `kit_check --deploy` 가 실패한다.
    "BACKUP": {
        "STATUS_FILE": env.text("BACKUP_STATUS_FILE"),
        "DESTINATION": env.text("BACKUP_DESTINATION"),
    },
    "SLOTS": {"storage.backend": _STORAGE_BACKEND},
    "ADAPTERS": {
        "storage.backend": {
            _STORAGE_BACKEND: {
                "default": {"ID": f"design-vault-{_STORAGE_BACKEND}", "OPTIONS": _STORAGE_OPTIONS}
            }
        }
    },
}
