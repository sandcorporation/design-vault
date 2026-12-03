"""디자인 상세·원문 내려받기·스크린샷·판 숨기기."""

from django.http import Http404, HttpRequest, HttpResponse, HttpResponseBase
from django.shortcuts import redirect, render
from django.utils.cache import get_conditional_response
from django.utils.http import content_disposition_header
from django.views.decorators.http import require_GET, require_POST
from sandcorp_kit.core.errors import NotFound
from sandcorp_kit.storage import service as storage

from vault.access import allowed_only
from vault.catalog import find_design, hide_design, original_files
from vault.licenses import redistributable
from vault.models import Design, Screenshot
from vault.screenshots import THUMBNAIL_TYPE, served_type
from vault.thumbnails import thumbnail_of

_COLOR_ROLES = (("background", "바탕"), ("surface", "카드"), ("text", "글자"), ("accent", "강조"))
_FONT_ROLES = (("display", "제목"), ("body", "본문"), ("mono", "고정폭"))


@require_GET
@allowed_only
def detail(request: HttpRequest, slug: str) -> HttpResponse:
    asked = request.GET.get("version")
    if asked is not None and not (asked.isascii() and asked.isdigit() and len(asked) <= 9):
        raise Http404
    design, versions = _find(slug, None if asked is None else int(asked))
    view = "mobile" if request.GET.get("view") == "mobile" else "desktop"
    originals = original_files(design)
    tabs = [("design", "DESIGN.md"), ("skill", "SKILL.md")]
    if originals:
        tabs.append(("original", "원문 파일"))
    tab = request.GET.get("tab", "design")
    if tab not in dict(tabs):
        tab = "design"
    shot, thumbs = _original_shots(design, view)
    colors = design.tokens["colors"]
    folder = f"~/.claude/skills/{design.slug}-design"
    context = {
        "design": design,
        "track": design.request.track,
        "versions": sorted(versions, reverse=True),
        "view": view,
        "tab": tab,
        "tabs": tabs,
        "shot": shot,
        "thumbs": thumbs,
        "originals": originals,
        "main_original": _main_original(originals),
        "redistributable": redistributable(design.source.get("license")),
        "colors": [
            {**colors[role], "label": label, "ratio": ratio}
            for (role, label), ratio in zip(_COLOR_ROLES, colors["ratio"], strict=True)
        ],
        "extra_colors": colors.get("extra", []),
        "fonts": [
            {**font, "label": label}
            for role, label in _FONT_ROLES
            if (font := design.tokens["typography"].get(role))
        ],
        "install": f"mkdir -p {folder} && mv ~/Downloads/{design.slug}-design.md {folder}/SKILL.md",
    }
    return render(request, "vault/detail.html", context)


@require_GET
@allowed_only
def download_design_md(request: HttpRequest, slug: str, version: int) -> HttpResponse:
    design, _ = _find(slug, version)
    return _attachment(design.design_md, "DESIGN.md")


@require_GET
@allowed_only
def download_skill_md(request: HttpRequest, slug: str, version: int) -> HttpResponse:
    design, _ = _find(slug, version)
    return _attachment(design.skill_md, f"{design.slug}-design.md")


@require_GET
@allowed_only
def download_original(request: HttpRequest, slug: str, version: int, index: int) -> HttpResponse:
    design, _ = _find(slug, version)
    files = original_files(design)
    if not redistributable(design.source.get("license")) or index >= len(files):
        raise Http404
    name = str(files[index]["path"]).replace("\\", "/").rsplit("/", 1)[-1]
    return _attachment(str(files[index]["content"]), name or "original.txt")


@require_GET
@allowed_only
def screenshot(request: HttpRequest, screenshot_id: int) -> HttpResponse:
    """제출돼 보이는 판의 것만. Content-Type 은 올릴 때 받는 표에 있는 값만 낸다."""
    shot, content_type = _visible_shot(screenshot_id)
    return _image(storage.read_bytes(shot.file), content_type)


@require_GET
@allowed_only
def thumbnail(request: HttpRequest, screenshot_id: int) -> HttpResponseBase:
    """원본과 같은 노출 규칙. 매번 다시 묻되(숨기면 404), 같으면 304 로 바이트를 아낀다."""
    shot, _ = _visible_shot(screenshot_id)
    small = thumbnail_of(shot.file)
    if small is None:
        raise Http404
    etag = f'"{small.sha256}"'
    unchanged = get_conditional_response(request, etag=etag)
    if unchanged is not None:
        unchanged["Cache-Control"] = "private, no-cache"
        return unchanged
    response = _image(storage.read_bytes(small), THUMBNAIL_TYPE)
    response["ETag"] = etag
    return response


def _visible_shot(screenshot_id: int) -> tuple[Screenshot, str]:
    """스크린샷 노출 규칙: 제출돼 보이는 판의 것, 받는 형식만. 아니면 404."""
    shot = (
        Screenshot.objects.select_related("file")
        .filter(pk=screenshot_id, status=Screenshot.Status.COMPLETE, design__hidden=False)
        .first()
    )
    content_type = None if shot is None else served_type(shot.file.content_type)
    if shot is None or content_type is None:
        raise Http404
    return shot, content_type


def _image(data: bytes, content_type: str) -> HttpResponse:
    response = HttpResponse(data, content_type=content_type)
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, no-cache"
    return response


@require_POST
@allowed_only
def hide(request: HttpRequest, slug: str, version: int) -> HttpResponse:
    try:
        remaining = hide_design(slug, version)
    except NotFound as missing:
        raise Http404 from missing
    return redirect("design", slug) if remaining else redirect("index")


def _find(slug: str, version: int | None) -> tuple[Design, list[int]]:
    try:
        return find_design(slug, version)
    except NotFound as missing:
        raise Http404 from missing


def _original_shots(design: Design, view: str) -> tuple[Screenshot | None, list[Screenshot]]:
    """원본 첫 화면(고른 보기)과 나머지 페이지마다 한 장."""
    shots = design.screenshots.filter(kind=Screenshot.Kind.ORIGINAL)
    pages: dict[int, Screenshot] = {}
    for shot in sorted(shots, key=lambda s: (s.page, s.viewport != view, -s.pk)):
        pages.setdefault(shot.page, shot)
    first = pages.pop(0, None)
    return first, list(pages.values())


def _main_original(files: list[dict[str, str]]) -> dict[str, str] | None:
    """비교 칸에 보일 한 파일: SKILL.md, DESIGN.md, 없으면 첫 파일."""
    names = [str(file["path"]).replace("\\", "/").rsplit("/", 1)[-1].lower() for file in files]
    for wanted in ("skill.md", "design.md"):
        if wanted in names:
            return files[names.index(wanted)]
    return files[0] if files else None


def _attachment(text: str, filename: str) -> HttpResponse:
    response = HttpResponse(text.encode(), content_type="text/plain; charset=utf-8")
    response["Content-Disposition"] = content_disposition_header(True, filename) or "attachment"
    response["X-Content-Type-Options"] = "nosniff"
    return response
