from collections.abc import Callable
from functools import partial
from urllib.parse import urlencode

from django.conf import settings
from django.db.models import Prefetch, prefetch_related_objects
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_POST
from sandcorp_kit.auth import session
from sandcorp_kit.core.errors import KitError

from vault.access import allowed_only, login_start_url
from vault.catalog import latest_designs
from vault.intake import retry, submit_skills, submit_url
from vault.models import Design, DesignRequest, Screenshot
from vault.requests import unfinished_requests
from vault.webhook import can_resend
from vault.webhook import resend as resend_hook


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
    return _write(request, partial(resend_hook, request_id))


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
    query = request.GET.get("q", "").strip()[:200]
    track = request.GET.get("track", "")
    if track not in DesignRequest.Track.values:
        track = ""
    rows = [
        {
            "request": r,
            "resend": can_resend(r),
            # 원천마다 가장 새 것만 보이므로, 실패면 처리 중인 것이 없다.
            "retry": r.status == "failed",
        }
        for r in unfinished_requests(query, track)
    ]
    designs = latest_designs(query, track)
    examples = Screenshot.objects.filter(
        kind=Screenshot.Kind.EXAMPLE, status=Screenshot.Status.COMPLETE
    ).order_by("page", "pk")
    prefetch_related_objects(designs, Prefetch("screenshots", examples, to_attr="examples"))
    context = {
        "rows": rows,
        "cards": [_card(design) for design in designs],
        "query": query,
        "track": track,
        "tracks": DesignRequest.Track.values,
        "url": url,
        "error": "" if refused is None else str(refused),
    }
    status = 200 if refused is None else refused.status
    return render(request, "vault/index.html", context, status=status)


def _card(design: Design) -> dict[str, object]:
    colors, typography = design.tokens["colors"], design.tokens["typography"]
    # 색·비율은 규격 검사를 지난 `#rrggbb` 와 정수다.
    roles = ("background", "surface", "text", "accent")
    return {
        "design": design,
        "preview": _preview(design.examples),  # type: ignore[attr-defined]  # prefetch to_attr
        "bar": [
            {"hex": colors[role]["hex"], "ratio": ratio}
            for role, ratio in zip(roles, colors["ratio"], strict=True)
        ],
        "fonts": dict.fromkeys(typography[role]["family"] for role in ("display", "body")),
        "radius": " · ".join(str(px) for px in design.tokens["radius"]["values_px"]),
    }


def _preview(examples: list[Screenshot]) -> Screenshot | None:
    """desktop 예시, 없으면 mobile 예시."""
    for viewport in (Screenshot.Viewport.DESKTOP, Screenshot.Viewport.MOBILE):
        for shot in examples:
            if shot.viewport == viewport:
                return shot
    return None


@require_GET
def login(request: HttpRequest) -> HttpResponse:
    start = login_start_url()
    if start is not None:
        # `next` 가 우리 주소인지는 키트 시작 길이 검사한다.
        start = f"{start}?{urlencode({'next': request.GET.get('next') or '/'}, safe='')}"
    return render(request, "vault/login.html", {"start": start})


@require_POST
def logout(request: HttpRequest) -> HttpResponse:
    session.logout(request)
    return redirect(settings.LOGIN_URL)
