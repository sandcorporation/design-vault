"""스크린샷 올리기. 업로드 검사(장수·형식·크기·바이트·픽셀)는 이 모듈의 서비스 함수에만 있다."""

import io
from collections.abc import Iterator
from contextlib import contextmanager

from PIL import Image
from sandcorp_kit.core.errors import NotFound, Rejected
from sandcorp_kit.core.principal import Principal
from sandcorp_kit.storage import service as storage
from sandcorp_kit.storage.errors import UploadMismatch
from sandcorp_kit.storage.policy import purpose

from vault.claims import fenced
from vault.design_schema import DesignRejected, missing_screenshots
from vault.discard import discard
from vault.models import Design, DesignRequest, Screenshot

MAX_SCREENSHOTS = 12
MAX_PAGE = 3  # source.pages 는 4개까지
MAX_BYTES = 5 * 1024 * 1024
MAX_WIDTH, MAX_HEIGHT = 4000, 20000
# content_type → (디코더, 확장자)
_FORMATS = {"image/png": ("PNG", "png"), "image/jpeg": ("JPEG", "jpg")}

# 폭 상한 x 높이 상한. 디코더의 폭탄 검사도 같은 값에서 걸린다.
Image.MAX_IMAGE_PIXELS = MAX_WIDTH * MAX_HEIGHT

PURPOSE = purpose(
    "screenshot",
    max_size=MAX_BYTES,
    content_types=tuple(_FORMATS),
    write_scope="design.write",
    read_scope="design.read",
)
# 목록용 작은 판. 등록은 앱 준비 때 한 번 import 되는 이 모듈에 둔다.
# JPEG: 좁고 긴 원본도 담는다(WebP 는 한 변 16383 까지).
THUMBNAIL_TYPE = "image/jpeg"
THUMBNAIL_PURPOSE = purpose(
    "thumbnail",
    max_size=MAX_BYTES,
    content_types=(THUMBNAIL_TYPE,),
    write_scope="design.write",
    read_scope="design.read",
)


class ScreenshotRejected(Rejected):
    code = "screenshot_rejected"


class ScreenshotLimit(Rejected):
    code = "screenshot_limit"


def begin_screenshot(
    principal: Principal,
    claim_id: str,
    *,
    kind: str,
    viewport: str,
    page: int,
    content_type: str,
    size: int,
    sha256: str,
) -> tuple[Screenshot, storage.Upload]:
    """자리 하나를 잡고 형식·크기를 묶은 서명 PUT 주소를 낸다."""
    problems: dict[str, list[str]] = {}
    if kind not in Screenshot.Kind.values:
        problems["kind"] = ["choice"]
    if viewport not in Screenshot.Viewport.values:
        problems["viewport"] = ["choice"]
    if not 0 <= page <= MAX_PAGE:
        problems["page"] = ["range"]
    if content_type not in _FORMATS:
        problems["content_type"] = ["not_allowed"]
    with fenced(claim_id) as request:
        if problems:
            raise ScreenshotRejected("올릴 수 없는 스크린샷입니다.", fields=problems)
        if request.screenshots.count() >= MAX_SCREENSHOTS:
            raise ScreenshotLimit("스크린샷은 요청당 12장까지입니다.")
        upload = storage.begin_upload(
            principal,
            PURPOSE.name,
            name=f"{kind}-{viewport}-{page}.{_FORMATS[content_type][1]}",
            size=size,
            content_type=content_type,
            sha256=sha256,
            related=str(request.pk),
        )
        shot = Screenshot.objects.create(
            request=request, kind=kind, viewport=viewport, page=page, file=upload.file
        )
    return shot, upload


def complete_screenshot(principal: Principal, claim_id: str, screenshot_id: int) -> Screenshot:
    """올라온 객체를 검사한다. 어긋나면 객체와 자리를 지우고 거부한다.

    디코드는 요청 행 잠금 밖에서 하고, 결과를 적을 때 claim 을 다시 확인한다."""
    with fenced(claim_id) as request:
        shot = _shot(request, screenshot_id)
    if shot.status == Screenshot.Status.COMPLETE:
        return shot
    checked = _check_object(principal, shot)
    with fenced(claim_id) as request:
        shot = _shot(request, screenshot_id)
        if shot.status == Screenshot.Status.COMPLETE:
            return shot
        if isinstance(checked, str):
            discard(request.screenshots.filter(pk=shot.pk))
        else:
            shot.width, shot.height = checked
            shot.status = Screenshot.Status.COMPLETE
            shot.save(update_fields=["width", "height", "status"])
    # 삭제를 커밋한 뒤에 거부한다.
    if isinstance(checked, str):
        raise ScreenshotRejected("올린 파일이 조건에 맞지 않습니다.", fields={"file": [checked]})
    return shot


def served_type(content_type: str) -> str | None:
    """내려줄 때의 Content-Type. 올릴 때 받는 표 밖이면 None."""
    return content_type if content_type in _FORMATS else None


def _shot(request: DesignRequest, screenshot_id: int) -> Screenshot:
    shot = request.screenshots.select_related("file").filter(pk=screenshot_id).first()
    if shot is None:
        raise NotFound("스크린샷이 없습니다.")
    return shot


def attach_screenshots(request: DesignRequest, design: Design, ids: list[int]) -> None:
    """제출한 스크린샷을 design 에 묶는다. 이 요청의 검사를 마친 것만, 필수 칸이 다 있어야 한다."""
    chosen = request.screenshots.filter(pk__in=ids, status=Screenshot.Status.COMPLETE)
    have = list(chosen.values_list("kind", "viewport", "page"))
    if len(have) != len(ids):
        raise DesignRejected("올리지 않은 스크린샷입니다.", fields={"screenshots": ["unknown"]})
    if missing := missing_screenshots(request.track, have):
        raise DesignRejected("필수 스크린샷이 없습니다.", fields={"screenshots": missing})
    chosen.update(design=design)


class TooLarge(ValueError):
    pass


@contextmanager
def open_bounded(data: bytes, content_type: str) -> Iterator[Image.Image]:
    """받는 형식의 디코더로만, 픽셀 상한 안의 그림만 푼다."""
    with Image.open(io.BytesIO(data), formats=[_FORMATS[content_type][0]]) as image:
        # open 은 머리만 읽는다 — 큰 그림은 풀기 전에 거부한다.
        width, height = image.size
        if width > MAX_WIDTH or height > MAX_HEIGHT:
            raise TooLarge
        image.load()
        yield image


def _check_object(principal: Principal, shot: Screenshot) -> tuple[int, int] | str:
    """키트의 크기·sha256·매직 바이트 검사 뒤 디코드·픽셀을 본다. 거부 까닭 또는 (폭, 높이)."""
    try:
        stored = storage.complete(principal, shot.file_id)
    except UploadMismatch as mismatch:
        return str(mismatch.extra.get("reason", "mismatch"))
    try:
        with open_bounded(storage.read_bytes(stored), stored.content_type) as image:
            width, height = image.size
    except TooLarge, Image.DecompressionBombError, Image.DecompressionBombWarning:
        return "pixels"
    except OSError, ValueError, SyntaxError:
        return "decode"
    return width, height
