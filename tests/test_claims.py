"""상태 흐름과 claim_id fencing."""

import threading

import pytest
from django.db import connection
from sandcorp_kit.audit.models import AuditEvent
from sandcorp_kit.auth.testing import FakeIssuer
from sandcorp_kit.core.clock import FixedClock

from tests.bot import Bot, image_bytes
from tests.designs import valid_design
from vault.claims import ClaimRefused, claim_request
from vault.jobs import run_cleanup
from vault.models import Design, DesignRequest, Screenshot
from vault.requests import create_request

pytestmark = pytest.mark.django_db

MINUTE = 60


def _request(url: str = "https://public.example.test/") -> DesignRequest:
    return create_request(url, source_type="url")


def test_full_flow_to_ready(bot: Bot) -> None:
    made = _request()
    assert [r["id"] for r in bot.ok("list_requests", status="queued")["requests"]] == [made.pk]
    claimed = bot.ok("claim_request", id=made.pk)
    assert claimed["request"]["status"] == "running"
    claim_id = claimed["claim_id"]
    design = bot.design(claim_id)
    submitted = bot.ok("submit_design", claim_id=claim_id, design=design)
    assert submitted == {"slug": "public-example-test", "version": 1}

    got = bot.ok("get_request", id=made.pk)
    assert got["status"] == "ready"
    assert "claim_id" not in got
    stored = Design.objects.get()
    assert set(stored.screenshots.values_list("pk", flat=True)) == set(design["screenshots"])
    listed = bot.ok("list_designs", query="sample", track="A")["designs"]
    assert [(d["slug"], d["version"]) for d in listed] == [("public-example-test", 1)]
    assert bot.ok("list_designs", track="B")["designs"] == []
    full = bot.ok("get_design", slug="public-example-test")
    assert full["skill_md"] == stored.skill_md
    assert full["versions"] == [1]
    assert bot.refused("get_design", slug="public-example-test", version=2) == "not_found"


def test_fail_flow(bot: Bot) -> None:
    made = _request()
    claim_id = bot.ok("claim_request", id=made.pk)["claim_id"]
    assert bot.ok("fail_request", claim_id=claim_id, reason="로그인 화면뿐") == {"status": "failed"}
    got = bot.ok("get_request", id=made.pk)
    assert (got["status"], got["error"]) == ("failed", "로그인 화면뿐")
    assert bot.refused("claim_request", id=made.pk) == "claim_refused"


def test_second_claim_is_refused(bot: Bot) -> None:
    made = _request()
    bot.ok("claim_request", id=made.pk)
    assert bot.refused("claim_request", id=made.pk) == "claim_refused"


@pytest.mark.django_db(transaction=True)
def test_concurrent_claims_give_one_claim() -> None:
    made = _request()
    barrier = threading.Barrier(2)
    outcomes: list[str] = []

    def take() -> None:
        try:
            barrier.wait(timeout=5)
            claim_request(made.pk)
            outcomes.append("claimed")
        except ClaimRefused:
            outcomes.append("refused")
        finally:
            connection.close()

    threads = [threading.Thread(target=take) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert sorted(outcomes) == ["claimed", "refused"]


def test_expiry_boundary_and_stale_claim(bot: Bot, clock: FixedClock) -> None:
    made = _request()
    old = bot.ok("claim_request", id=made.pk)["claim_id"]
    data = image_bytes()
    begun = bot.ok("upload_screenshot", **bot.begin(old, data))
    clock.advance(15 * MINUTE - 1)
    assert bot.refused("claim_request", id=made.pk) == "claim_refused"
    clock.advance(2)
    # 만료만으로도 쓰기가 막힌다(아직 아무도 다시 집지 않았다).
    assert bot.refused("upload_screenshot", **bot.begin(old, data)) == "stale_claim"
    new = bot.ok("claim_request", id=made.pk)["claim_id"]
    assert new != old
    assert not Screenshot.objects.exists()  # 앞 claim 이 올리던 것은 버린다

    for tool, arguments in (
        ("upload_screenshot", bot.begin(old, data)),
        ("complete_screenshot", {"claim_id": old, "id": begun["id"]}),
        ("submit_design", {"claim_id": old, "design": valid_design()}),
        ("fail_request", {"claim_id": old, "reason": "x"}),
        ("extend_claim", {"claim_id": old}),
    ):
        assert bot.refused(tool, **arguments) == "stale_claim", tool
    assert bot.ok("get_request", id=made.pk)["status"] == "running"


@pytest.mark.parametrize("claim_id", ["", "nope"])
def test_unknown_claim_is_stale(bot: Bot, claim_id: str) -> None:
    _request()  # claim 이 없는 행의 빈 claim_id 와 맞아서는 안 된다
    assert bot.refused("fail_request", claim_id=claim_id, reason="x") == "stale_claim"


def test_extend_is_capped_at_an_hour(bot: Bot, clock: FixedClock) -> None:
    made = _request()
    claimed = bot.ok("claim_request", id=made.pk)
    claim_id = claimed["claim_id"]
    for _ in range(6):
        extended = bot.ok("extend_claim", claim_id=claim_id)
    assert extended["claim_expires_at"].startswith("2026-01-01T01:00:00")
    clock.advance(60 * MINUTE)
    assert bot.refused("extend_claim", claim_id=claim_id) == "stale_claim"


def test_writes_after_ready_are_refused(bot: Bot) -> None:
    made = _request()
    claim_id = bot.ok("claim_request", id=made.pk)["claim_id"]
    design = bot.design(claim_id)
    bot.ok("submit_design", claim_id=claim_id, design=design)
    assert bot.refused("submit_design", claim_id=claim_id, design=design) == "stale_claim"
    data = image_bytes()
    assert bot.refused("upload_screenshot", **bot.begin(claim_id, data)) == "stale_claim"
    assert bot.refused("fail_request", claim_id=claim_id, reason="x") == "stale_claim"
    assert bot.refused("claim_request", id=made.pk) == "claim_refused"
    assert Design.objects.count() == 1


def test_submit_refusals_change_nothing(bot: Bot) -> None:
    made = _request()
    claim_id = bot.ok("claim_request", id=made.pk)["claim_id"]
    design = bot.design(claim_id)
    cases: list[tuple[dict[str, object], str, str]] = [
        ({"screenshots": design["screenshots"][:3]}, "design_rejected", "screenshots"),
        ({"screenshots": [*design["screenshots"], 999_999]}, "design_rejected", "screenshots"),
        ({"example_html": "<script>1</script>"}, "design_rejected", "example_html"),
        ({"skill_md": "자유 글"}, "design_rejected", "design"),
        (
            {"source": {**design["source"], "pages": ["https://private.example.test/"]}},
            "input_refused",
            "source.pages.0",
        ),
        (
            {"source": {**design["source"], "value": "https://127.0.0.1/"}},
            "input_refused",
            "source.value",
        ),
        ({"source": {**design["source"], "type": "repo"}}, "design_rejected", "source.type"),
    ]
    for changes, code, field in cases:
        error = bot.error("submit_design", claim_id=claim_id, design={**design, **changes})
        assert error["error"] == code, error
        assert field in error["fields"], error
    assert not Design.objects.exists()
    assert not Screenshot.objects.filter(design__isnull=False).exists()
    bot.ok("submit_design", claim_id=claim_id, design=design)


def test_screenshot_of_another_request_is_refused(bot: Bot) -> None:
    other = _request("https://public.example.test/other")
    other_claim = bot.ok("claim_request", id=other.pk)["claim_id"]
    foreign = bot.shots(other_claim)
    made = _request()
    claim_id = bot.ok("claim_request", id=made.pk)["claim_id"]
    design = bot.design(claim_id)
    design["screenshots"] = foreign
    assert bot.refused("submit_design", claim_id=claim_id, design=design) == "design_rejected"
    assert bot.refused("complete_screenshot", claim_id=claim_id, id=foreign[0]) == "not_found"


def test_read_scope_cannot_write(idp: FakeIssuer, clock: FixedClock) -> None:
    reader = Bot(idp, client_id="design-reader", scope="design:read")
    made = _request()
    assert reader.ok("list_requests")["requests"][0]["id"] == made.pk
    for tool, arguments in (
        ("claim_request", {"id": made.pk}),
        ("extend_claim", {"claim_id": "x"}),
        ("submit_design", {"claim_id": "x", "design": {}}),
        ("fail_request", {"claim_id": "x", "reason": "x"}),
        ("complete_screenshot", {"claim_id": "x", "id": 1}),
        ("upload_screenshot", reader.begin("x", b"x")),
    ):
        response = reader.rpc(tool, arguments)
        assert response.status_code == 403, tool
        assert response.json()["error"]["data"]["error"] == "insufficient_scope", tool


def _audited() -> list[str]:
    rows = AuditEvent.objects.filter(action="mcp.tool.called")
    return sorted(row.meta["tool"] for row in rows)


def test_every_call_is_audited_and_refusals_are_security_events(bot: Bot) -> None:
    made = _request()
    bot.ok("list_requests")
    claim_id = bot.ok("claim_request", id=made.pk)["claim_id"]
    assert bot.refused("fail_request", claim_id="wrong", reason="비밀이 아닌 이유") == "stale_claim"
    bot.ok("fail_request", claim_id=claim_id, reason="이유")
    assert _audited() == ["claim_request", "fail_request", "fail_request", "list_requests"]
    # claim_id·본문 같은 값은 감사에 남기지 않는다.
    assert claim_id not in str(list(AuditEvent.objects.values_list("meta", flat=True)))
    refused = AuditEvent.objects.filter(kind=AuditEvent.Kind.SECURITY)
    assert [(row.action, row.meta["reason"]) for row in refused] == [
        ("fail_request", "stale_claim")
    ]


def _listed(bot: Bot, status: str) -> list[int]:
    return [row["id"] for row in bot.ok("list_requests", status=status)["requests"]]


def test_expired_running_is_claimable(bot: Bot, clock: FixedClock) -> None:
    dead = _request("https://public.example.test/dead")
    bot.ok("claim_request", id=dead.pk)
    clock.advance(15 * MINUTE)
    live = _request("https://public.example.test/live")
    bot.ok("claim_request", id=live.pk)
    waiting = _request("https://public.example.test/waiting")
    failed = _request("https://public.example.test/failed")
    bot.ok("fail_request", claim_id=bot.ok("claim_request", id=failed.pk)["claim_id"], reason="x")

    assert _listed(bot, "claimable") == [dead.pk, waiting.pk]
    assert _listed(bot, "queued") == [waiting.pk]
    for request_id in _listed(bot, "claimable"):
        bot.ok("claim_request", id=request_id)
    assert _listed(bot, "claimable") == []


def test_abandoned_running_is_failed_by_cleanup(bot: Bot, clock: FixedClock) -> None:
    made = _request()
    claim_id = bot.ok("claim_request", id=made.pk)["claim_id"]
    bot.upload(claim_id)
    clock.advance((15 + 60) * MINUTE - 1)
    assert run_cleanup()["abandoned"] == 0
    assert bot.ok("get_request", id=made.pk)["status"] == "running"

    clock.advance(1)
    assert run_cleanup()["abandoned"] == 1
    got = bot.ok("get_request", id=made.pk)
    assert (got["status"], got["error"]) == ("failed", "처리 시간 초과")
    assert got["claim_expires_at"] is None
    assert not Screenshot.objects.exists()
    assert bot.refused("extend_claim", claim_id=claim_id) == "stale_claim"
    _request()  # 같은 원천을 다시 요청할 수 있다


# 10
@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"value": "https://other.example.test/"}, "source.value"),
        ({"value": "https://public.example.test/other"}, "source.value"),
        ({"pages": ["https://other.example.test/"]}, "source.pages.0"),
        (
            {"pages": ["https://public.example.test/", "https://sub.public.example.test/"]},
            "source.pages.1",
        ),
    ],
)
def test_submit_with_other_source_is_refused(
    bot: Bot, changes: dict[str, object], field: str
) -> None:
    made = _request()
    claim_id = bot.ok("claim_request", id=made.pk)["claim_id"]
    design = bot.design(claim_id)
    other = {**design, "source": {**design["source"], **changes}}
    error = bot.error("submit_design", claim_id=claim_id, design=other)
    assert error["error"] == "design_rejected"
    assert list(error["fields"]) == [field]
    assert not Design.objects.exists()


def test_repository_pages_stay_in_the_repository(bot: Bot) -> None:
    url = "https://github.com/example/skills/tree/main/clean"
    made = create_request(url, source_type="skill")
    claim_id = bot.ok("claim_request", id=made.pk)["claim_id"]
    design = {**valid_design("skill"), "screenshots": bot.shots(claim_id, kinds=("example",))}
    outside = "https://github.com/example/other/blob/main/DESIGN.md"
    design["source"]["pages"] = [outside]
    error = bot.error("submit_design", claim_id=claim_id, design=design)
    assert list(error["fields"]) == ["source.pages.0"]
    design["source"]["pages"] = ["https://github.com/Example/skills/blob/main/README.md"]
    bot.ok("submit_design", claim_id=claim_id, design=design)
