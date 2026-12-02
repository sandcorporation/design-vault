"""시험 데이터."""

from django.conf import settings
from django.contrib.auth.models import User
from sandcorp_kit.auth.clients import disable_client, register_client
from sandcorp_kit.auth.models import ExternalIdentity
from sandcorp_kit.core.clock import now
from sandcorp_kit.core.context import default_tenant
from sandcorp_kit.core.ops import system_principal


def user_with_sub(
    sub: str,
    *,
    provider: str = "sandcorp",
    issuer: str | None = None,
    username: str | None = None,
) -> User:
    user = User.objects.create(username=username or f"user-{provider}-{sub}")
    # `sandcorp_kit.auth.testing` 에 연결된 신원을 만드는 공개 도우미가 없어 모델을 직접 만든다.
    ExternalIdentity.objects.create(
        user=user,
        provider=provider,
        issuer=settings.TEST_ISSUER if issuer is None else issuer,
        provider_sub=sub,
        linked_at=now(),
    )
    return user


def bot_client(client_id: str, role: str = "design_bot") -> None:
    register_client(
        settings.TEST_ISSUER,
        client_id,
        role,
        tenant=default_tenant(),
        principal=system_principal("tests", "cli"),
    )


def disable_bot_client(client_id: str) -> None:
    disable_client(settings.TEST_ISSUER, client_id, principal=system_principal("tests", "cli"))
