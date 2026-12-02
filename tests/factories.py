"""시험 데이터."""

from django.conf import settings
from django.contrib.auth.models import User
from sandcorp_kit.auth.models import ClientRoleAssignment, ExternalIdentity, FederatedClient
from sandcorp_kit.core.clock import now
from sandcorp_kit.core.context import default_tenant
from sandcorp_kit.perm.models import Role


def user_with_sub(sub: str, *, provider: str = "oidc", username: str | None = None) -> User:
    user = User.objects.create(username=username or f"user-{provider}-{sub}")
    ExternalIdentity.objects.create(user=user, provider=provider, provider_sub=sub, linked_at=now())
    return user


def bot_client(client_id: str) -> None:
    """등록된 서비스 클라이언트와 `design_bot` 역할. 등록 수단은 sandcorp-kit#175 가 준다."""
    client = FederatedClient.objects.create(
        iss=settings.TEST_ISSUER, client_id=client_id, name=client_id
    )
    ClientRoleAssignment.objects.create(
        client=client,
        tenant=default_tenant(),
        role=Role.objects.get(key="design_bot", tenant__isnull=True),
        granted_at=now(),
    )
