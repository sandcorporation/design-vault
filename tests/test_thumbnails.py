"""목록 카드의 예시 화면 썸네일 — 고르기·대체·질의 수·만들기와 다시 쓰기."""

import io
import os
import subprocess
import sys
from collections.abc import Callable, Iterable
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Any

import pytest
from django.conf import settings
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from PIL import Image
from sandcorp_kit.storage.backends import Stat
from sandcorp_kit.storage.fake import STORE, FakeStorage
from sandcorp_kit.storage.models import StoredFile
from selectolax.lexbor import LexborHTMLParser, LexborNode

from tests.bot import Bot, image_bytes
from tests.designs import valid_design
from tests.factories import user_with_sub
from vault.models import Design, Screenshot
from vault.requests import create_request

pytestmark = pytest.mark.django_db

AssertQueries = Callable[[int], AbstractContextManager[Any]]


@pytest.fixture
def owner(client: Client) -> Client:
    client.force_login(user_with_sub("owner-sub"))
    return client


def _submit(bot: Bot, number: int = 0, desktop: bytes | None = None) -> Design:
    url = f"https://public.example.test/{number}"
    made = create_request(url, source_type="url")
    claim_id = bot.ok("claim_request", id=made.pk)["claim_id"]
    shots = [
        bot.upload(
            claim_id,
            desktop if (kind, viewport) == ("example", "desktop") else None,
            kind=kind,
            viewport=viewport,
        )
        for kind in ("original", "example")
        for viewport in ("desktop", "mobile")
    ]
    design = valid_design()
    design["screenshots"] = shots
    design["source"] = {"type": "url", "value": url, "pages": [url]}
    bot.ok("submit_design", claim_id=claim_id, design=design)
    return Design.objects.get(request=made)


def _shot(design: Design, viewport: str, kind: str = "example") -> Screenshot:
    return design.screenshots.get(kind=kind, viewport=viewport)


def _drop(design: Design, *viewports: str) -> None:
    design.screenshots.filter(kind="example", viewport__in=viewports).update(status="pending")


def _previews(client: Client) -> list[LexborNode]:
    response = client.get("/")
    assert response.status_code == 200
    return LexborHTMLParser(response.content.decode()).css(".card > a.preview:first-child")


def _sources(preview: LexborNode) -> list[str | None]:
    return [img.attributes.get("src") for img in preview.css("img")]


def _thumb(shot: Screenshot) -> str:
    return f"/screenshots/{shot.pk}/thumbnail"


def test_card_shows_the_desktop_example(bot: Bot, owner: Client) -> None:
    made = _submit(bot)
    (preview,) = _previews(owner)
    assert preview.attributes["href"] == f"/designs/{made.slug}"
    (img,) = preview.css("img")
    assert img.attributes["src"] == _thumb(_shot(made, "desktop"))
    assert img.attributes["loading"] == "lazy"
    assert not img.attributes["alt"]


def test_card_falls_back_to_mobile_then_to_color_box(bot: Bot, owner: Client) -> None:
    made = _submit(bot)
    _drop(made, "desktop")
    (preview,) = _previews(owner)
    assert _sources(preview) == [_thumb(_shot(made, "mobile"))]

    _drop(made, "mobile")  # 원본 종류는 남아 있지만 고르지 않는다
    (preview,) = _previews(owner)
    assert _sources(preview) == []
    assert not preview.text().strip()
    assert [span.attributes["style"] for span in preview.css("span")] == [
        "width:60%;background:#ffffff",
        "width:25%;background:#f4f5f7",
        "width:10%;background:#111318",
        "width:5%;background:#2f5bea",
    ]


def test_older_and_hidden_versions_are_not_used(bot: Bot, owner: Client) -> None:
    old = _submit(bot)
    new = _submit(bot, 1)
    Design.objects.filter(pk=new.pk).update(slug=old.slug, version=2)
    _drop(new, "desktop", "mobile")
    (preview,) = _previews(owner)
    assert _sources(preview) == []  # 옛 판의 그림을 빌리지 않는다

    Design.objects.filter(pk=new.pk).update(hidden=True)
    (preview,) = _previews(owner)
    assert _sources(preview) == [_thumb(_shot(old, "desktop"))]


def test_query_count_does_not_grow_with_cards(
    bot: Bot, owner: Client, django_assert_num_queries: AssertQueries
) -> None:
    _submit(bot)
    with CaptureQueriesContext(connection) as one:
        owner.get("/")
    single = len(one)  # 다음 요청이 질의 기록을 비운다
    _submit(bot, 1)
    _submit(bot, 2)
    with django_assert_num_queries(single):
        assert len(_previews(owner)) == 3


def test_thumbnail_is_made_once_and_reused(
    bot: Bot, owner: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = _submit(bot, desktop=image_bytes(960, 1200))
    shot = _shot(made, "desktop")
    writes: list[str] = []
    put = FakeStorage.put

    def counted(self: FakeStorage, key: str, stream: Iterable[bytes], content_type: str) -> Stat:
        writes.append(key)
        return put(self, key, stream, content_type)

    monkeypatch.setattr(FakeStorage, "put", counted)
    first = owner.get(_thumb(shot))
    second = owner.get(_thumb(shot))

    assert first.status_code == second.status_code == 200
    assert first.content == second.content
    assert len(writes) == 1
    assert first["Content-Type"] == "image/jpeg"
    assert first["X-Content-Type-Options"] == "nosniff"
    assert first["Cache-Control"] == "private, no-cache"
    with Image.open(io.BytesIO(first.content)) as image:
        assert (image.format, image.size) == ("JPEG", (480, 600))
    stored = StoredFile.objects.get(purpose="thumbnail")
    assert (stored.related, stored.name) == (shot.file_id, f"{shot.file_id}.jpg")

    again = owner.get(_thumb(shot), headers={"If-None-Match": first["ETag"]})
    assert again.status_code == 304


def test_small_original_is_not_enlarged(bot: Bot, owner: Client) -> None:
    made = _submit(bot)
    response = owner.get(_thumb(_shot(made, "desktop")))
    with Image.open(io.BytesIO(response.content)) as image:
        assert image.size == (4, 4)


def test_thumbnail_follows_the_exposure_rule(bot: Bot, owner: Client) -> None:
    made = _submit(bot)
    shot = _shot(made, "desktop")
    seen = owner.get(_thumb(shot))
    assert seen.status_code == 200

    _drop(made, "desktop")
    assert owner.get(_thumb(shot)).status_code == 404
    Screenshot.objects.update(status="complete")
    Design.objects.update(hidden=True)
    assert owner.get(_thumb(shot)).status_code == 404
    cached = owner.get(_thumb(shot), headers={"If-None-Match": seen["ETag"]})
    assert cached.status_code == 404
    assert owner.get("/screenshots/999999/thumbnail").status_code == 404


def test_thumbnail_needs_login(bot: Bot, client: Client) -> None:
    made = _submit(bot)
    response = client.get(_thumb(_shot(made, "desktop")))
    assert response.status_code == 302
    assert not StoredFile.objects.filter(purpose="thumbnail").exists()


@pytest.mark.parametrize(
    "broken", [b"\x89PNG\r\n\x1a\nbroken", image_bytes(4001, 1)], ids=["garbage", "too-wide"]
)
def test_unreadable_original_has_no_thumbnail(bot: Bot, owner: Client, broken: bytes) -> None:
    made = _submit(bot)
    shot = _shot(made, "desktop")
    (place,) = [place for place in STORE if place[1] == shot.file.key]
    STORE[place] = (broken, "image/png")
    assert owner.get(_thumb(shot)).status_code == 404
    assert not StoredFile.objects.filter(purpose="thumbnail").exists()


# Pillow 의 버퍼는 tracemalloc 에 안 잡혀 새 프로세스의 RSS 최고점(VmHWM)을 잰다.
_PEAK = """
import sys, types, django
django.setup()
from vault import thumbnails

def kib(key):
    return next(int(line.split()[1]) for line in open("/proc/self/status") if line.startswith(key))

data = open(sys.argv[1], "rb").read()
thumbnails.storage.read_bytes = lambda stored: data
before = kib("VmRSS")
made = thumbnails._shrink(types.SimpleNamespace(content_type="image/png"))
assert made is not None
print(kib("VmHWM") - before)
"""


def test_large_original_is_not_copied_at_full_size(tmp_path: Path) -> None:
    width, height = 2000, 4000
    source = tmp_path / "large.png"
    Image.new("RGBA", (width, height)).save(source, compress_level=1)
    done = subprocess.run(
        [sys.executable, "-c", _PEAK, str(source)],
        check=True,
        capture_output=True,
        text=True,
        cwd=settings.BASE_DIR,
        env={**os.environ, "DJANGO_SETTINGS_MODULE": "tests.settings"},
    )
    decoded = width * height * 4 // 1024  # 푼 원본 한 벌(KiB)
    # 원본 크기 복사가 하나라도 생기면 두 벌이 된다.
    assert int(done.stdout) < decoded * 1.5


def test_thumbnail_of_a_transparent_palette_image_is_white(bot: Bot, owner: Client) -> None:
    buffer = io.BytesIO()
    image = Image.new("P", (1000, 700), 0)
    image.putpalette([0, 0, 0])
    image.save(buffer, "PNG", transparency=0)
    made = _submit(bot, desktop=buffer.getvalue())
    response = owner.get(_thumb(_shot(made, "desktop")))
    with Image.open(io.BytesIO(response.content)) as small:
        assert small.size == (480, 336)
        assert small.getextrema() == ((255, 255), (255, 255), (255, 255))
