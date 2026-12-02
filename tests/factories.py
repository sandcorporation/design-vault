"""시험 데이터."""

from django.contrib.auth.models import User
from sandcorp_kit.auth.models import ExternalIdentity
from sandcorp_kit.core.clock import now


def user_with_sub(sub: str, *, provider: str = "oidc", username: str | None = None) -> User:
    user = User.objects.create(username=username or f"user-{provider}-{sub}")
    ExternalIdentity.objects.create(user=user, provider=provider, provider_sub=sub, linked_at=now())
    return user
