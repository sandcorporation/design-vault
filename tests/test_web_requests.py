"""웹 입력·웹훅·다시 보내기·다시 요청."""

import json
import re
from collections.abc import Generator

import pytest
from django.conf import settings
from django.test import Client
from sandcorp_kit.auth.testing import FAKE_PUBLIC_IP
from sandcorp_kit.core.clock import FixedClock
from sandcorp_kit.core.outbound import Network
from sandcorp_kit.core.outbound.testing import FakeNetwork, FakeReply

from tests.factories import user_with_sub
from vault import claims, outbound
from vault.inputs import InputRefused, check_input_url
from vault.models import DesignRequest
from vault.requests import create_request

pytestmark = pytest.mark.django_db

HOOK = "https://hooks.example.test/designer/test-hook"
TREE = "https://api.github.com/repos/owner/skills/git/trees/HEAD"


@pytest.fixture
def network() -> Generator[FakeNetwork]:
    public = ("hooks.example.test", "api.github.com", "github.com", "public.example.test")
    dns = {host: [FAKE_PUBLIC_IP] for host in (*public, "www.public.example.test")}
    dns |= {"private.example.test": ["10.0.0.5"], "localhost": ["127.0.0.1"]}
    fake = FakeNetwork(dns)
    fake.reply(HOOK, status=202)
    with outbound.use_network(fake.network):
        yield fake


@pytest.fixture
def owner(client: Client) -> Client:
    client.force_login(user_with_sub("owner-sub"))
    return client


def _tree(network: FakeNetwork, *paths: str, url: str = TREE) -> None:
    network.reply(url, json={"tree": [{"path": path, "type": "blob"} for path in paths]})


def _hooks(network: FakeNetwork) -> list[object]:
    return [json.loads(call.body) for call in network.calls if call.method == "POST"]


def _send(client: Client, url: str) -> int:
    return int(client.post("/requests", {"url": url}).status_code)


def test_address_is_queued_and_hook_is_sent(
    owner: Client, network: FakeNetwork, clock: FixedClock
) -> None:
    assert _send(owner, "https://public.example.test/") == 302
    made = DesignRequest.objects.get()
    assert (made.track, made.source_type, made.status) == ("A", "url", "queued")
    assert made.webhook_attempts == 1
    assert made.webhook_sent_at == clock.now()
    assert made.requested_by
    assert _hooks(network) == [{"kind": "design-vault", "request_id": made.pk}]
    assert "public.example.test" in owner.get("/").content.decode()


@pytest.mark.parametrize(
    "url",
    [
        "http://public.example.test/",
        "https://private.example.test/",
        "https://localhost/",
        "https://192.168.0.2/",
        "https://[::ffff:10.0.0.1]/",
        "",
    ],
)
def test_input_rule_applies_on_the_web(owner: Client, network: FakeNetwork, url: str) -> None:
    assert _send(owner, url) == 400
    assert not DesignRequest.objects.exists()
    assert network.calls == []


def test_duplicate_is_refused(owner: Client, network: FakeNetwork) -> None:
    assert _send(owner, "https://public.example.test/") == 302
    assert _send(owner, "https://www.public.example.test") == 409
    assert DesignRequest.objects.count() == 1
    assert len(_hooks(network)) == 1


@pytest.mark.parametrize(
    "failure",
    [{"status": 500}, {"status": 302}, {"fail": "connect"}, {"seconds": 60.0}],
)
def test_hook_failure_keeps_request_queued(
    owner: Client, network: FakeNetwork, failure: dict[str, object]
) -> None:
    network.reply(HOOK, **failure)  # type: ignore[arg-type]
    assert _send(owner, "https://public.example.test/") == 302
    made = DesignRequest.objects.get()
    assert (made.status, made.webhook_attempts) == ("queued", 1)


@pytest.mark.parametrize("hook", ["", "http://hooks.example.test/x", "not a url"])
def test_unusable_hook_setting_keeps_request_queued(
    owner: Client, network: FakeNetwork, settings: object, hook: str
) -> None:
    settings.DESIGNER_WEBHOOK_URL = hook  # type: ignore[attr-defined]
    assert _send(owner, "https://public.example.test/") == 302
    assert DesignRequest.objects.get().status == "queued"
    assert network.calls == []


def test_resend_shows_when_delayed_and_stops_after_three(
    owner: Client, network: FakeNetwork, clock: FixedClock
) -> None:
    _send(owner, "https://public.example.test/")
    made = DesignRequest.objects.get()
    resend = f"/requests/{made.pk}/resend"
    page = owner.get("/").content.decode()
    assert resend not in page and "대기 지연" not in page
    clock.advance(10 * 60 + 1)
    page = owner.get("/").content.decode()
    assert resend in page and "대기 지연" in page

    assert [owner.post(resend).status_code for _ in range(3)] == [302, 302, 302]
    assert owner.post(resend).status_code == 409
    made.refresh_from_db()
    assert made.webhook_attempts == 4
    assert _hooks(network) == [{"kind": "design-vault", "request_id": made.pk}] * 4
    assert resend not in owner.get("/").content.decode()


def test_resend_only_while_queued(owner: Client, network: FakeNetwork) -> None:
    made = create_request("https://public.example.test/", source_type="url")
    claims.claim_request(made.pk)
    assert owner.post(f"/requests/{made.pk}/resend").status_code == 409
    assert owner.post("/requests/999999/resend").status_code == 404
    assert network.calls == []


def test_retry_makes_a_new_request_for_a_failed_one(owner: Client, network: FakeNetwork) -> None:
    made = create_request("https://public.example.test/", source_type="url")
    retry = f"/requests/{made.pk}/retry"
    assert owner.post(retry).status_code == 409
    claimed = claims.claim_request(made.pk)
    claims.fail_request(claimed.claim_id, "로그인 화면뿐")
    page = owner.get("/").content.decode()
    assert "로그인 화면뿐" in page and retry in page

    assert owner.post(retry).status_code == 302
    new = DesignRequest.objects.exclude(pk=made.pk).get()
    assert (new.status, new.source_key) == ("queued", made.source_key)
    assert _hooks(network) == [{"kind": "design-vault", "request_id": new.pk}]
    assert owner.post(retry).status_code == 409  # 이미 처리 중
    assert retry not in owner.get("/").content.decode()


def test_repository_without_skill_is_track_a(owner: Client, network: FakeNetwork) -> None:
    _tree(network, "src/app.css", "README.md")
    assert _send(owner, "https://github.com/owner/skills") == 302
    made = DesignRequest.objects.get()
    assert (made.track, made.source_type, made.source_key) == ("A", "repo", "github:owner/skills")


def test_single_skill_is_track_b(owner: Client, network: FakeNetwork) -> None:
    _tree(network, "brand/SKILL.md", "brand/DESIGN.md", "README.md")
    assert _send(owner, "https://github.com/owner/skills") == 302
    made = DesignRequest.objects.get()
    assert (made.track, made.source_type) == ("B", "skill")
    assert made.source == "https://github.com/owner/skills/tree/HEAD/brand"
    assert made.source_key == "github:owner/skills/brand"


def test_file_address_with_ref(owner: Client, network: FakeNetwork) -> None:
    url = "https://api.github.com/repos/owner/skills/git/trees/main"
    _tree(network, "a/DESIGN.md", "ab/DESIGN.md", "b/DESIGN.md", url=url)
    assert _send(owner, "https://github.com/owner/skills/blob/main/a/DESIGN.md") == 302
    assert DesignRequest.objects.get().source == "https://github.com/owner/skills/tree/main/a"


def test_many_skills_are_chosen(owner: Client, network: FakeNetwork) -> None:
    _tree(network, "a/SKILL.md", "b/DESIGN.md", "SKILL.md", "c d/SKILL.md")
    url = "https://github.com/owner/skills"
    response = owner.post("/requests", {"url": url})
    assert response.status_code == 200
    page = response.content.decode()
    assert re.findall(r'name="folder" value="([^"]*)"', page) == ["", "a", "b", "c d"]
    assert not DesignRequest.objects.exists()

    assert owner.post("/requests/choose", {"url": url, "folder": ["b"]}).status_code == 302
    assert [r.source_key for r in DesignRequest.objects.all()] == ["github:owner/skills/b"]

    # 「전부」는 요청을 하나씩 쌓는다. 이미 처리 중인 것은 건너뛴다.
    assert owner.post("/requests/choose", {"url": url, "all": "1"}).status_code == 302
    assert sorted(r.source_key for r in DesignRequest.objects.all()) == [
        "github:owner/skills",
        "github:owner/skills/a",
        "github:owner/skills/b",
        "github:owner/skills/c%20d",
    ]
    assert {r.track for r in DesignRequest.objects.all()} == {"B"}
    assert len(_hooks(network)) == 4


def test_all_stops_sending_hooks_after_a_failure(owner: Client, network: FakeNetwork) -> None:
    _tree(network, "a/SKILL.md", "b/SKILL.md", "c/SKILL.md")
    network.reply(HOOK, fail="connect")
    url = "https://github.com/owner/skills"
    assert owner.post("/requests/choose", {"url": url, "all": "1"}).status_code == 302
    assert sorted(r.webhook_attempts for r in DesignRequest.objects.all()) == [0, 0, 1]


@pytest.mark.parametrize("folders", [[], ["z"], ["a", "../a"]])
def test_chosen_folder_must_be_found(
    owner: Client, network: FakeNetwork, folders: list[str]
) -> None:
    _tree(network, "a/SKILL.md", "b/SKILL.md")
    data = {"url": "https://github.com/owner/skills", "folder": folders}
    assert owner.post("/requests/choose", data).status_code == 400
    assert not DesignRequest.objects.exists()


@pytest.mark.parametrize(
    "reply",
    [{"status": 404}, {"status": 403}, {"fail": "connect"}, {"body": b"{"}, {"json": []}],
)
def test_unreadable_repository_is_refused(
    owner: Client, network: FakeNetwork, reply: dict[str, object]
) -> None:
    network.reply(TREE, **reply)  # type: ignore[arg-type]
    assert _send(owner, "https://github.com/owner/skills") == 400
    assert not DesignRequest.objects.exists()


@pytest.mark.parametrize("url", ["https://github.com/owner", "https://github.com/owner/..%2f/x"])
def test_github_address_without_repository(owner: Client, network: FakeNetwork, url: str) -> None:
    assert _send(owner, url) in (302, 400)
    assert all(call.host != "api.github.com" for call in network.calls)


WRITES = ["/requests", "/requests/choose", "/requests/1/resend", "/requests/1/retry"]


@pytest.mark.parametrize("path", WRITES)
def test_writes_need_an_allowed_account(client: Client, network: FakeNetwork, path: str) -> None:
    data = {"url": "https://public.example.test/"}
    assert client.post(path, data)["Location"].startswith(settings.LOGIN_URL)
    client.force_login(user_with_sub("other-sub"))
    assert client.post(path, data).status_code == 403
    assert not DesignRequest.objects.exists()
    assert network.calls == []


@pytest.mark.parametrize("path", WRITES)
def test_writes_need_csrf(network: FakeNetwork, path: str) -> None:
    client = Client(enforce_csrf_checks=True)
    client.force_login(user_with_sub("owner-sub"))
    assert client.post(path, {"url": "https://public.example.test/"}).status_code == 403
    assert not DesignRequest.objects.exists()


def test_resend_before_delay_is_refused(
    owner: Client, network: FakeNetwork, clock: FixedClock
) -> None:
    _send(owner, "https://public.example.test/")
    made = DesignRequest.objects.get()
    resend = f"/requests/{made.pk}/resend"
    assert owner.post(resend).status_code == 409
    clock.advance(10 * 60)  # 10분을 넘겨야 대기 지연
    assert owner.post(resend).status_code == 409
    made.refresh_from_db()
    assert (made.webhook_attempts, len(_hooks(network))) == (1, 1)
    clock.advance(1)
    assert owner.post(resend).status_code == 302
    assert len(_hooks(network)) == 2


def test_all_with_claimed_request_still_redirects(owner: Client, network: FakeNetwork) -> None:
    """첫 알림에 깬 봇이 뒤 요청까지 집고 하나는 사라져도 목록으로 돌아간다."""
    _tree(network, "a/SKILL.md", "b/SKILL.md", "c/SKILL.md")

    def wake(_: object) -> FakeReply:
        second, third = DesignRequest.objects.order_by("pk")[1:]
        claims.claim_request(second.pk)
        third.delete()
        return FakeReply(status=202)

    network.route(HOOK, wake)
    data = {"url": "https://github.com/owner/skills", "all": "1"}
    assert owner.post("/requests/choose", data).status_code == 302
    assert len(_hooks(network)) == 1


def test_resend_limit_is_the_same_when_first_hook_skipped(
    owner: Client, network: FakeNetwork, clock: FixedClock
) -> None:
    """첫 알림이 실패해 알리지 않은 요청도 「처음 1 + 다시 3」이다."""
    _tree(network, "a/SKILL.md", "b/SKILL.md")
    network.reply(HOOK, fail="connect")
    owner.post("/requests/choose", {"url": "https://github.com/owner/skills", "all": "1"})
    network.reply(HOOK, status=202)
    clock.advance(10 * 60 + 1)
    for made in DesignRequest.objects.order_by("pk"):
        resend = f"/requests/{made.pk}/resend"
        assert [owner.post(resend).status_code for _ in range(4)] == [302, 302, 302, 409]
        made.refresh_from_db()
        assert made.webhook_attempts == 4
        assert resend not in owner.get("/").content.decode()


def test_retry_rechecks_address(owner: Client, network: FakeNetwork) -> None:
    made = create_request("https://public.example.test/", source_type="url")
    claims.fail_request(claims.claim_request(made.pk).claim_id, "x")
    network.answers("public.example.test", ["10.0.0.5"])
    assert owner.post(f"/requests/{made.pk}/retry").status_code == 400
    assert DesignRequest.objects.count() == 1
    assert network.calls == []


@pytest.mark.parametrize("choice", [{"all": "1"}, {"folder": ["a"]}])
def test_choose_refuses_private(
    owner: Client, network: FakeNetwork, choice: dict[str, object]
) -> None:
    network.answers("github.com", ["10.0.0.5"])
    data = {"url": "https://github.com/owner/skills", **choice}
    assert owner.post("/requests/choose", data).status_code == 400
    assert not DesignRequest.objects.exists()
    assert network.calls == []  # 저장소를 읽기 전에 거른다


def test_input_check_uses_the_outbound_override() -> None:
    fake = FakeNetwork({"only-here.example.net": ["10.0.0.1"]})
    with outbound.use_network(fake.network), pytest.raises(InputRefused) as refused:
        check_input_url("https://only-here.example.net/")
    assert refused.value.fields == {"url": ["private_address"]}
    assert fake.resolved == ["only-here.example.net"]
    assert isinstance(outbound.current_network(), Network)
