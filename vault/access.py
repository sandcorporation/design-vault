"""사람 접근 규칙. 판정은 `identity_allowed` 한 함수다.

로그인(`allow_social_login`·`create_account`)과 로그인 뒤 모든 화면(`allowed_only`)이 거친다.
"""

import hashlib
from collections.abc import Callable
from functools import wraps
from typing import cast

from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import AnonymousUser, User
from django.contrib.auth.views import redirect_to_login
from django.http import HttpRequest, HttpResponseBase
from django.shortcuts import render
from django.urls import reverse
from sandcorp_kit.auth.models import ExternalIdentity
from sandcorp_kit.auth.social import SocialProfile


def identity_allowed(provider: str, issuer: str, sub: str) -> bool:
    """설정 제공자·설정 발급자의 `sub` 가 허용 목록에 있을 때만. 하나라도 비면 거부."""
    return (
        provider == settings.DESIGN_VAULT_LOGIN_PROVIDER
        and bool(issuer)
        and issuer == settings.DESIGN_VAULT_OIDC_ISSUER
        and sub in settings.DESIGN_VAULT_ALLOWED_SUBS
    )


def is_allowed(user: User | AnonymousUser) -> bool:
    if not isinstance(user, User) or not user.is_active:
        return False
    linked = ExternalIdentity.objects.filter(user_id=user.pk)
    return any(
        identity_allowed(*row) for row in linked.values_list("provider", "issuer", "provider_sub")
    )


def allow_social_login(profile: SocialProfile) -> bool:
    """키트 `ALLOW_SOCIAL_LOGIN` — 거부하면 세션이 생기지 않는다."""
    return identity_allowed(profile.provider, profile.issuer, profile.sub)


def create_account(profile: SocialProfile) -> User | None:
    """키트 `ON_FIRST_SOCIAL_LOGIN` — 허용된 신원의 첫 로그인에 비밀번호 없는 계정을 만든다."""
    if not allow_social_login(profile):
        return None
    key = hashlib.sha256(f"{profile.issuer}\n{profile.sub}".encode()).hexdigest()[:32]
    user, _ = User.objects.get_or_create(
        username=f"{profile.provider}-{key}", defaults={"password": make_password(None)}
    )
    return user


def login_start_url() -> str | None:
    """설정 제공자의 로그인 시작 주소. 제공자가 없으면 `None`."""
    name = settings.DESIGN_VAULT_LOGIN_PROVIDER
    if name not in settings.SANDCORP_KIT["AUTH"]["PROVIDERS"]:
        return None
    return reverse("kit-auth-social-start", args=[name])


def allowed_only[V: Callable[..., HttpResponseBase]](view: V) -> V:
    """미로그인은 `/login` 으로(세션을 쓰지 않는다), 허용 목록 밖은 403."""

    @wraps(view)
    def wrapper(request: HttpRequest, *args: object, **kwargs: object) -> HttpResponseBase:
        user = request.user
        if not user.is_authenticated:
            # 로그인 시작 주소로 바로 보내면 키트가 익명 방문마다 세션 행을 만든다.
            return redirect_to_login(request.get_full_path(), settings.LOGIN_URL)
        if not is_allowed(user):
            return render(request, "vault/forbidden.html", status=403)
        return view(request, *args, **kwargs)

    return cast(V, wrapper)
