"""사람 접근 규칙. 판정은 `identity_allowed` 한 함수다.

로그인(`allow_social_login`·`create_account`)과 로그인 뒤 모든 화면(`allowed_only`), `/mcp` 의
사람 토큰(`require_human_token`)이 거친다.
"""

import hashlib
from collections.abc import Callable
from dataclasses import replace
from functools import wraps
from typing import cast

from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import AnonymousUser, User
from django.contrib.auth.views import redirect_to_login
from django.db import transaction
from django.http import HttpRequest, HttpResponse, HttpResponseBase
from django.shortcuts import render
from django.urls import reverse
from sandcorp_kit.audit.security import refuse
from sandcorp_kit.auth.models import ExternalIdentity
from sandcorp_kit.auth.resource import ACCESS_TOKEN_ATTR
from sandcorp_kit.auth.social import SocialProfile
from sandcorp_kit.auth.tokens import ACCOUNT_KIND_CLAIM, AccessToken
from sandcorp_kit.core.context import default_tenant, with_tenant
from sandcorp_kit.core.errors import NotPermitted
from sandcorp_kit.core.middleware import answer
from sandcorp_kit.core.models import Membership
from sandcorp_kit.core.ops import system_principal
from sandcorp_kit.perm.conf import MEMBER_MANAGE
from sandcorp_kit.perm.roles import assign_role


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
    return _account(profile.provider, profile.issuer, profile.sub)


def _account(provider: str, issuer: str, sub: str) -> User:
    key = hashlib.sha256(f"{issuer}\n{sub}".encode()).hexdigest()[:32]
    user, _ = User.objects.get_or_create(
        username=f"{provider}-{key}", defaults={"password": make_password(None)}
    )
    return user


def require_human_token(access: AccessToken) -> None:
    """`/mcp` 의 사람 토큰 규칙. 아니면 403.

    인증 서버는 대표 토큰에 `acct` 를 싣지 않고 회원 토큰에는 `acct=member` 를 싣는다. 표지가
    있으면 허용 목록과 무관하게 거부한다. 서명·`aud`·만료는 키트가 먼저 본다(401).
    """
    if ACCOUNT_KIND_CLAIM in access.claims:
        reason = "account_kind"
    elif not identity_allowed(settings.DESIGN_VAULT_LOGIN_PROVIDER, access.issuer.iss, access.sub):
        reason = "not_allowed"
    else:
        return
    raise refuse(NotPermitted("허용되지 않은 계정입니다."), "auth.token.rejected", reason)


def first_human_token(access: AccessToken) -> User:
    """키트 `ON_FIRST_FEDERATED_LOGIN` — 허용된 사람에게 계정·멤버십·역할을 만든다(멱등).

    쓸 수 있는 스코프는 토큰의 스코프와 이 역할이 함께 허락한 것이다.
    """
    require_human_token(access)
    tenant = default_tenant()
    with transaction.atomic(), with_tenant(tenant):
        user = _account(settings.DESIGN_VAULT_LOGIN_PROVIDER, access.issuer.iss, access.sub)
        membership, _ = Membership.objects.get_or_create(
            tenant=tenant, user=user, defaults={"status": Membership.Status.ACTIVE}
        )
        # 키트의 배정 지킴을 지나는 데 필요한 것만 든 시스템 주체.
        assigner = replace(
            system_principal("vault.human_token", "cli"),
            tenant_id=tenant.pk,
            scopes=frozenset({MEMBER_MANAGE, "design.read", "design.write"}),
        )
        assign_role(assigner, membership.pk, "design_human")
    return user


# sandcorp-kit 이슈 #210 반영 판으로 올릴 때 지움: 키트 훅은 첫 연결에만 불린다.
class HumanTokenGate:
    """`BearerMiddleware` 바로 뒤. 사람 토큰은 요청마다 다시 본다(목록에서 빼면 곧바로 403)."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        access: AccessToken | None = getattr(request, ACCESS_TOKEN_ATTR, None)
        if access is not None and not access.is_client:
            try:
                require_human_token(access)
            except NotPermitted as error:
                return answer(request, error)
        return self.get_response(request)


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
