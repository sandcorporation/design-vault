"""서명 PUT 업로드 검사와 청소 작업."""

from typing import Any

import pytest
from sandcorp_kit.audit.models import AuditEvent
from sandcorp_kit.core.clock import FixedClock
from sandcorp_kit.storage.fake import STORE
from sandcorp_kit.storage.models import StoredFile

from tests.bot import Bot, image_bytes
from vault.jobs import cleanup_files
from vault.models import Screenshot
from vault.requests import create_request

pytestmark = pytest.mark.django_db

MIB = 1024 * 1024


@pytest.fixture
def claim_id(bot: Bot) -> str:
    made = create_request("https://public.example.test/", source_type="url")
    return str(bot.ok("claim_request", id=made.pk)["claim_id"])


def _objects() -> list[str]:
    return [key for _, key in STORE]


def test_upload_and_complete(bot: Bot, claim_id: str) -> None:
    data = image_bytes(30, 40, "JPEG")
    begun = bot.ok("upload_screenshot", **bot.begin(claim_id, data, content_type="image/jpeg"))
    assert begun["upload"]["method"] == "PUT"
    assert bot.put(begun["upload"], data) == 200
    done = bot.ok("complete_screenshot", claim_id=claim_id, id=begun["id"])
    assert done == {"id": begun["id"], "status": "complete", "width": 30, "height": 40}
    assert bot.ok("complete_screenshot", claim_id=claim_id, id=begun["id"]) == done


@pytest.mark.parametrize(
    "changes",
    [
        {"size": 5 * MIB + 1},
        {"size": 0},
        {"content_type": "image/gif"},
        {"content_type": "image/svg+xml"},
        {"kind": "other"},
        {"viewport": "tablet"},
        {"page": 4},
        {"page": -1},
        {"sha256": "x"},
    ],
)
def test_upload_arguments_are_refused(bot: Bot, claim_id: str, changes: dict[str, Any]) -> None:
    arguments = bot.begin(claim_id, image_bytes())
    arguments.update(changes)
    result = bot.rpc("upload_screenshot", arguments).json()["result"]
    assert result["isError"], result
    refused = AuditEvent.objects.filter(kind=AuditEvent.Kind.SECURITY)
    assert [row.action for row in refused] == ["upload_screenshot"]
    assert not Screenshot.objects.exists()
    assert not StoredFile.objects.exists()


def test_signed_url_binds_size_and_type(bot: Bot, claim_id: str) -> None:
    data = image_bytes()
    upload = bot.ok("upload_screenshot", **bot.begin(claim_id, data))["upload"]
    assert bot.put(upload, data + b"x") == 403
    assert bot.put({**upload, "headers": {"Content-Type": "image/jpeg"}}, data) == 403
    assert _objects() == []


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(b"GIF89a" + bytes(40), id="매직 바이트 위조"),
        pytest.param(image_bytes(image_format="JPEG"), id="형식이 선언과 다름"),
        pytest.param(b"\x89PNG\r\n\x1a\n" + bytes(40), id="머리만 PNG"),
        pytest.param(image_bytes(200, 200)[:-40], id="잘린 PNG"),
        pytest.param(image_bytes(4001, 1), id="폭 초과"),
        pytest.param(image_bytes(1, 20001), id="높이 초과"),
    ],
)
def test_bad_object_is_deleted(bot: Bot, claim_id: str, data: bytes) -> None:
    begun = bot.ok("upload_screenshot", **bot.begin(claim_id, data))
    assert bot.put(begun["upload"], data) == 200
    code = bot.refused("complete_screenshot", claim_id=claim_id, id=begun["id"])
    assert code == "screenshot_rejected"
    assert not Screenshot.objects.exists()
    assert _objects() == []
    assert list(StoredFile.objects.values_list("status", flat=True)) == ["deleted"]


def test_largest_allowed_pixels(bot: Bot, claim_id: str) -> None:
    bot.upload(claim_id, image_bytes(4000, 1))
    bot.upload(claim_id, image_bytes(1, 20000), viewport="mobile")


def test_complete_without_object_is_refused(bot: Bot, claim_id: str) -> None:
    begun = bot.ok("upload_screenshot", **bot.begin(claim_id, image_bytes()))
    code = bot.refused("complete_screenshot", claim_id=claim_id, id=begun["id"])
    assert code == "screenshot_rejected"


def test_thirteenth_is_refused(bot: Bot, claim_id: str) -> None:
    data = image_bytes()
    for number in range(12):
        bot.ok("upload_screenshot", **bot.begin(claim_id, data, page=number % 4))
    assert bot.refused("upload_screenshot", **bot.begin(claim_id, data)) == "screenshot_limit"
    assert Screenshot.objects.count() == 12


def test_submit_needs_completed_screenshots(bot: Bot, claim_id: str) -> None:
    design = bot.design(claim_id)
    pending = bot.ok("upload_screenshot", **bot.begin(claim_id, image_bytes()))["id"]
    design["screenshots"] = [*design["screenshots"], pending]
    assert bot.refused("submit_design", claim_id=claim_id, design=design) == "design_rejected"


def test_cleanup(bot: Bot, claim_id: str, clock: FixedClock) -> None:
    design = bot.design(claim_id)
    spare = bot.upload(claim_id)
    bot.ok("upload_screenshot", **bot.begin(claim_id, image_bytes()))
    bot.ok("submit_design", claim_id=claim_id, design=design)

    failed = create_request("https://public.example.test/failed", source_type="url")
    failed_claim = bot.ok("claim_request", id=failed.pk)["claim_id"]
    bot.upload(failed_claim)
    bot.ok("fail_request", claim_id=failed_claim, reason="x")

    running = create_request("https://public.example.test/running", source_type="url")
    running_claim = bot.ok("claim_request", id=running.pk)["claim_id"]
    kept = bot.upload(running_claim)

    assert cleanup_files() == 3  # 남은 완료분·pending·실패 요청 것
    assert set(Screenshot.objects.values_list("pk", flat=True)) == {*design["screenshots"], kept}
    assert spare not in set(Screenshot.objects.values_list("pk", flat=True))
    assert len(_objects()) == len(design["screenshots"]) + 1

    clock.advance(2 * 3600)  # claim 이 끝난 running 의 것도 지운다
    assert cleanup_files() == 1
