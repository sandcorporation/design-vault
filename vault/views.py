from django.conf import settings
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET, require_http_methods, require_POST
from sandcorp_kit.auth import session
from sandcorp_kit.core.errors import KitError

from vault.access import allowed_only


@require_GET
@allowed_only
def index(request: HttpRequest) -> HttpResponse:
    return render(request, "vault/index.html")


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
