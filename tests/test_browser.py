"""진짜 브라우저(설치된 Chrome)로 보는 화면 — CSP 아래에서 화면이 움직이고 예시가 갇혀 있는지."""

from collections.abc import Generator
from pathlib import Path

import pytest
from django.conf import settings
from django.db import connections
from django.test import Client
from playwright.sync_api import Browser, Page, expect, sync_playwright
from pytest_django import DjangoDbBlocker
from pytest_django.live_server_helper import LiveServer

from conftest import call_failed_key
from tests.bot import Bot
from tests.factories import user_with_sub
from vault.models import Design
from vault.requests import create_request

# 브라우저 시험 하나의 본문 벽시계 한도(초).
pytestmark = pytest.mark.timeout(3, func_only=True)
EXAMPLE = "<!doctype html><style>h1{color:#2f5bea}</style><h1>예시 화면</h1>"
# 검사를 지나칠 수 없는 값이다. 검사가 놓쳤다고 치고 둘째 막(sandbox·CSP)을 본다.
HOSTILE = (
    "<h1 id=t>정적</h1><script>document.getElementById('t').textContent='실행됨'</script>"
    "<img src=x onerror=\"document.getElementById('t').textContent='실행됨'\">"
)


@pytest.fixture(scope="module")
def browser(django_db_setup: None, django_db_blocker: DjangoDbBlocker) -> Generator[Browser]:
    # Playwright 동기 API 는 이 스레드에 이벤트 루프를 두고, 루프 안팎의 Django 연결은 서로 다른
    # 객체다. 시험 DB 는 루프 전에 만들고(지울 때 닫는 것이 바깥 연결), 안의 연결은 여기서 닫는다.
    with pytest.MonkeyPatch.context() as patch:
        # 동기 API 는 같은 스레드에 이벤트 루프를 둔다. 시험의 ORM 호출을 허락한다.
        patch.setenv("DJANGO_ALLOW_ASYNC_UNSAFE", "1")
        with sync_playwright() as playwright:
            chrome = playwright.chromium.launch(
                channel="chrome",
                # 시험은 바깥에 나가지 않는다 — 브라우저 스스로의 요청도 이름을 못 푼다.
                args=["--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost"],
            )
            yield chrome
            chrome.close()
            with django_db_blocker.unblock():
                connections.close_all()


@pytest.fixture
def page(
    browser: Browser, live_server: LiveServer, client: Client, request: pytest.FixtureRequest
) -> Generator[Page]:
    client.force_login(user_with_sub("owner-sub"))
    session = client.cookies[settings.SESSION_COOKIE_NAME].value
    context = browser.new_context(
        base_url=live_server.url, permissions=["clipboard-read", "clipboard-write"]
    )
    context.add_cookies(
        [{"name": settings.SESSION_COOKIE_NAME, "value": session, "url": live_server.url}]
    )
    # 시험은 바깥에 나가지 않는다.
    context.route(lambda url: not url.startswith(live_server.url), lambda route: route.abort())
    # DOM 스냅숏은 sandbox 예시 안에 스크립트를 넣으려다 콘솔 오류를 낸다 — 화면 사진만 남긴다.
    context.tracing.start(screenshots=True)
    opened = context.new_page()
    opened.set_default_timeout(2_500)
    yield opened
    # 추적 파일은 실패한 시험만 남긴다.
    failed = request.node.stash.get(call_failed_key, False)
    trace = Path("test-results") / f"{request.node.name}.zip" if failed else None
    context.tracing.stop(path=trace)
    context.close()


def test_list_to_detail_copy_and_hide(page: Page, bot: Bot) -> None:
    made = create_request("https://public.example.test/", source_type="url")
    claim_id = bot.ok("claim_request", id=made.pk)["claim_id"]
    bot.ok("submit_design", claim_id=claim_id, design=bot.design(claim_id, example_html=EXAMPLE))
    problems: list[str] = []
    page.on("console", lambda m: problems.append(m.text) if m.type == "error" else None)

    page.goto("/")
    page.get_by_role("link", name="Sample 결").click()
    example = page.frame_locator("iframe.example").locator("h1")
    expect(example).to_have_text("예시 화면")
    expect(example).to_have_css("color", "rgb(47, 91, 234)")
    swatch = page.locator('[data-copy="#2f5bea"]')
    swatch.click()
    expect(swatch).to_have_attribute("data-copied", "")
    assert page.evaluate("navigator.clipboard.readText()") == "#2f5bea"
    assert problems == []

    hide = page.get_by_role("button", name="이 판 숨기기")
    page.once("dialog", lambda dialog: dialog.dismiss())
    hide.click()
    assert not Design.objects.get().hidden
    page.once("dialog", lambda dialog: dialog.accept())
    hide.click()
    expect(page.get_by_text("저장한 디자인이 없습니다.")).to_be_visible()
    assert Design.objects.get().hidden


def test_example_cannot_run_script(page: Page, bot: Bot) -> None:
    made = create_request("https://public.example.test/", source_type="url")
    claim_id = bot.ok("claim_request", id=made.pk)["claim_id"]
    bot.ok("submit_design", claim_id=claim_id, design=bot.design(claim_id))
    Design.objects.update(example_html=HOSTILE)

    page.goto(f"/designs/{Design.objects.get().slug}")  # load 사건까지 기다린다
    expect(page.frame_locator("iframe.example").locator("h1")).to_have_text("정적")
