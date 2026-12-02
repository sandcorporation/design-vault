from collections.abc import Callable
from functools import partial

from django.conf import settings
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET, require_http_methods, require_POST
from sandcorp_kit.auth import session
from sandcorp_kit.core.errors import KitError

from vault.access import allowed_only
from vault.intake import retry, submit_skills, submit_url
from vault.models import DesignRequest
from vault.webhook import MAX_RESENDS, notify

_LISTED = 200


@require_GET
@allowed_only
def index(request: HttpRequest) -> HttpResponse:
    return _index(request)


@require_POST
@allowed_only
def add_request(request: HttpRequest) -> HttpResponse:
    url = request.POST.get("url", "").strip()
    try:
        choice = submit_url(url, requested_by=_who(request))
    except KitError as refused:
        return _index(request, refused, url=url)
    if choice is None:
        return redirect("index")
    return render(request, "vault/choose.html", {"choice": choice})


@require_POST
@allowed_only
def choose_skills(request: HttpRequest) -> HttpResponse:
    url = request.POST.get("url", "")
    folders = None if "all" in request.POST else request.POST.getlist("folder")
    return _write(request, partial(submit_skills, url, folders, requested_by=_who(request)))


@require_POST
@allowed_only
def resend(request: HttpRequest, request_id: int) -> HttpResponse:
    return _write(request, partial(notify, request_id))


@require_POST
@allowed_only
def retry_request(request: HttpRequest, request_id: int) -> HttpResponse:
    return _write(request, partial(retry, request_id, requested_by=_who(request)))


def _write(request: HttpRequest, action: Callable[[], object]) -> HttpResponse:
    try:
        action()
    except KitError as refused:
        return _index(request, refused)
    return redirect("index")


def _who(request: HttpRequest) -> str:
    return str(request.user.pk)


def _index(request: HttpRequest, refused: KitError | None = None, url: str = "") -> HttpResponse:
    requests = list(DesignRequest.objects.order_by("-created_at", "-pk")[:_LISTED])
    # 다시 요청은 같은 원천이 처리 중이 아닐 때만 보인다.
    active = {r.source_key for r in requests if r.status in ("queued", "running")}
    rows = [
        {
            "request": r,
            "resend": r.delayed and r.webhook_attempts <= MAX_RESENDS,
            "retry": r.status == "failed" and r.source_key not in active,
        }
        for r in requests
    ]
    context = {"rows": rows, "url": url, "error": "" if refused is None else str(refused)}
    status = 200 if refused is None else refused.status
    return render(request, "vault/index.html", context, status=status)


@require_http_methods(["GET", "POST"])
def login(request: HttpRequest) -> HttpResponse:
    """키트 세션 로그인. 인증·잠금은 키트 서비스가 한다."""
    target = request.POST.get("next") or request.GET.get("next") or "/"
    if not url_has_allowed_host_and_scheme(
        target, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        target = "/"
    error = ""
    status = 200
    if request.method == "POST":
        try:
            step = session.login_password(
                request, request.POST.get("username", ""), request.POST.get("password", "")
            )
        except KitError as failed:
            error, status = str(failed), failed.status
        else:
            if step == "ok":
                return redirect(target)
            error, status = "2단계 인증 계정은 지원하지 않습니다", 400
    context = {"next": target, "error": error, "login_url": settings.LOGIN_URL}
    return render(request, "vault/login.html", context, status=status)


@require_POST
def logout(request: HttpRequest) -> HttpResponse:
    session.logout(request)
    return redirect(settings.LOGIN_URL)
