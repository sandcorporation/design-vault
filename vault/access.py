"""사람 접근 규칙. 판정은 `is_allowed` 한 함수, 모든 화면은 `allowed_only` 를 거친다."""

from collections.abc import Callable
from functools import wraps
from typing import cast

from django.conf import settings
from django.contrib.auth.models import AnonymousUser, User
from django.contrib.auth.views import redirect_to_login
from django.http import HttpRequest, HttpResponseBase
from django.shortcuts import render
from sandcorp_kit.auth.models import ExternalIdentity


def is_allowed(user: User | AnonymousUser) -> bool:
    """로그인 제공자의 `sub` 가 허용 목록에 있는 계정만. 목록이 비면 아무도 못 들어간다."""
    allowed = settings.DESIGN_VAULT_ALLOWED_SUBS
    if not isinstance(user, User) or not user.is_active or not allowed:
        return False
    return ExternalIdentity.objects.filter(
        user_id=user.pk,
        provider=settings.DESIGN_VAULT_LOGIN_PROVIDER,
        provider_sub__in=allowed,
    ).exists()


def allowed_only[V: Callable[..., HttpResponseBase]](view: V) -> V:
    """미로그인은 로그인으로, 허용 목록 밖은 403."""

    @wraps(view)
    def wrapper(request: HttpRequest, *args: object, **kwargs: object) -> HttpResponseBase:
        user = request.user
        if not user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if not is_allowed(user):
            return render(request, "vault/forbidden.html", status=403)
        return view(request, *args, **kwargs)

    return cast(V, wrapper)
