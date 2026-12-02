"""목록·상세·원문 내려받기·스크린샷 응답·판 숨기기."""

import copy
import re
from typing import Any

import pytest
from django.test import Client
from sandcorp_kit.storage.models import StoredFile
from selectolax.lexbor import LexborHTMLParser

from tests.bot import Bot, image_bytes
from tests.designs import valid_design
from tests.factories import user_with_sub
from vault import claims
from vault.models import Design, DesignRequest, Screenshot
from vault.requests import create_request

pytestmark = pytest.mark.django_db

URL = "https://public.example.test/"
SKILL = "https://github.com/example/skills/tree/main/clean"
EXAMPLE = '<!doctype html><title>x</title><h1 class="a">"따옴표" &amp; <b>굵게</b></h1>'


@pytest.fixture
def owner(client: Client) -> Client:
    client.force_login(user_with_sub("owner-sub"))
    return client


def _submit(bot: Bot, url: str = URL, **changes: Any) -> Design:
    """트랙 A 디자인 하나를 봇 입구로 만든다. 원본 둘째 화면까지 올린다."""
    made = create_request(url, source_type="url")
    claim_id = bot.ok("claim_request", id=made.pk)["claim_id"]
    design = bot.design(claim_id, example_html=EXAMPLE, **changes)
    design["source"] = {"type": "url", "value": url, "pages": [url, f"{URL}pricing"]}
    design["screenshots"].append(bot.upload(claim_id, kind="original", page=1))
    bot.ok("submit_design", claim_id=claim_id, design=design)
    return Design.objects.get(request=made)


def _submit_skill(bot: Bot, license_: str | None = "MIT") -> Design:
    made = create_request(SKILL, source_type="skill")
    claim_id = bot.ok("claim_request", id=made.pk)["claim_id"]
    design = valid_design("skill")
    design["name"] = "Clean 결"
    design["source"]["original_files"] = [
        {"path": "clean/SKILL.md", "content": "# Clean <b>원문</b>\n"}
    ]
    if license_ is None:
        del design["source"]["license"]
    else:
        design["source"]["license"] = license_
    design["screenshots"] = bot.shots(claim_id, kinds=("example",))
    bot.ok("submit_design", claim_id=claim_id, design=design)
    return Design.objects.get(request=made)


def _page(client: Client, path: str) -> LexborHTMLParser:
    response = client.get(path)
    assert response.status_code == 200, path
    return LexborHTMLParser(response.content.decode())


def _attrs(tree: LexborHTMLParser, selector: str, name: str) -> list[str]:
    return [node.attributes.get(name) or "" for node in tree.css(selector)]


def _csp(header: str) -> dict[str, list[str]]:
    parts = (part.split() for part in header.split(";") if part.strip())
    return {part[0]: sorted(part[1:]) for part in parts}


def test_example_is_sandboxed_and_escaped(bot: Bot, owner: Client) -> None:
    made = _submit(bot)
    response = owner.get(f"/designs/{made.slug}")
    body = response.content.decode()

    frames = LexborHTMLParser(body).css("iframe")
    assert len(frames) == 1
    attributes = frames[0].attributes
    assert not attributes["sandbox"]  # 값이 비어 있어 아무 것도 허용하지 않는다
    assert "allow-" not in body
    assert set(attributes) == {"sandbox", "srcdoc", "title", "class"}
    assert attributes["srcdoc"] == EXAMPLE
    # 예시는 속성 값 안에만 있고 앱 문서의 마크업이 되지 않는다.
    assert EXAMPLE not in body
    assert "<b>굵게</b>" not in body

    policy = _csp(response["Content-Security-Policy"])
    nonce = policy.pop("script-src")
    assert len(nonce) == 1 and nonce[0].startswith("'nonce-")
    assert policy == {
        "default-src": ["'none'"],
        "style-src": sorted(["'unsafe-inline'", "https://fonts.googleapis.com"]),
        "img-src": sorted(["data:", "'self'"]),
        "font-src": sorted(["data:", "https://fonts.gstatic.com"]),
        "base-uri": ["'none'"],
        "form-action": ["'self'"],
        "frame-ancestors": ["'none'"],
    }
    # 인라인 스크립트는 그 응답의 nonce 를 단 하나뿐이다.
    scripts = LexborHTMLParser(body).css("script")
    assert [f"'nonce-{node.attributes['nonce']}'" for node in scripts] == nonce
    assert not re.search(r"\son[a-z]+=", body.replace(EXAMPLE, ""))


@pytest.mark.parametrize("path", ["/", "/login"])
def test_every_page_has_the_policy(owner: Client, path: str) -> None:
    assert _csp(owner.get(path)["Content-Security-Policy"])["default-src"] == ["'none'"]


def test_detail_of_a_copied_page(bot: Bot, owner: Client) -> None:
    made = _submit(bot)
    shots = {(s.kind, s.viewport, s.page): s.pk for s in Screenshot.objects.all()}
    tree = _page(owner, f"/designs/{made.slug}")
    assert _attrs(tree, "img.shot", "src") == [f"/screenshots/{shots['original', 'desktop', 0]}"]
    assert _attrs(tree, ".thumbs img", "src") == [f"/screenshots/{shots['original', 'desktop', 1]}"]
    copied = _attrs(tree, "[data-copy]", "data-copy")
    assert copied[:4] == ["#ffffff", "#f4f5f7", "#111318", "#2f5bea"]
    assert made.prompt_line in copied
    assert any(value.endswith(f"~/.claude/skills/{made.slug}-design/SKILL.md") for value in copied)
    text = tree.body.text() if tree.body else ""
    for value in ("Inter", "여백을 넉넉히 둔다", "강조색을 넓게 칠하지 않는다"):
        assert value in text
    assert [node.text() for node in tree.css("pre")] == [made.design_md]
    assert "원문 파일" not in text

    tree = _page(owner, f"/designs/{made.slug}?view=mobile&tab=skill")
    assert _attrs(tree, "img.shot", "src") == [f"/screenshots/{shots['original', 'mobile', 0]}"]
    assert [node.text() for node in tree.css("pre")] == [made.skill_md]


@pytest.mark.parametrize(
    ("kind", "name", "field"),
    [("design.md", "DESIGN.md", "design_md"), ("SKILL.md", "{slug}-design.md", "skill_md")],
)
def test_download(bot: Bot, owner: Client, kind: str, name: str, field: str) -> None:
    made = _submit(bot)
    response = owner.get(f"/designs/{made.slug}/1/{kind}")
    assert response.status_code == 200
    assert response["Content-Type"] == "text/plain; charset=utf-8"
    assert response["X-Content-Type-Options"] == "nosniff"
    expected = f'attachment; filename="{name.format(slug=made.slug)}"'
    assert response["Content-Disposition"] == expected
    assert response.content.decode() == getattr(made, field)


def test_original_with_license(bot: Bot, owner: Client) -> None:
    made = _submit_skill(bot)
    path = f"/designs/{made.slug}/1/original/0"
    tree = _page(owner, f"/designs/{made.slug}?tab=original")
    assert path in _attrs(tree, "a", "href")
    assert "# Clean <b>원문</b>\n" in [node.text() for node in tree.css("pre")]
    assert not tree.css("b")
    assert not tree.css("img.shot")  # B 는 원문 파일 ↔ 예시
    response = owner.get(path)
    assert response.content.decode() == "# Clean <b>원문</b>\n"
    assert response["Content-Type"] == "text/plain; charset=utf-8"
    assert response["Content-Disposition"] == 'attachment; filename="SKILL.md"'
    assert owner.get(f"/designs/{made.slug}/1/original/1").status_code == 404


@pytest.mark.parametrize("license_", [None, "Proprietary", "CC-BY-NC-ND-4.0", "MIT 아님"])
def test_original_download_needs_a_license(bot: Bot, owner: Client, license_: str | None) -> None:
    made = _submit_skill(bot, license_)
    path = f"/designs/{made.slug}/1/original/0"
    for tab in ("design", "original"):
        assert path not in owner.get(f"/designs/{made.slug}?tab={tab}").content.decode()
    assert owner.get(path).status_code == 404


def test_copied_page_has_no_original_download(bot: Bot, owner: Client) -> None:
    made = _submit(bot)
    Design.objects.filter(pk=made.pk).update(
        source={**made.source, "license": "MIT", "original_files": [{"path": "a", "content": "a"}]}
    )
    assert owner.get(f"/designs/{made.slug}/1/original/0").status_code == 404


def test_screenshot_response(bot: Bot, owner: Client) -> None:
    made = _submit(bot)
    shot = made.screenshots.order_by("pk")[0]
    response = owner.get(f"/screenshots/{shot.pk}")
    assert response.status_code == 200
    assert response.content == image_bytes()
    assert response["Content-Type"] == "image/png"
    assert response["X-Content-Type-Options"] == "nosniff"
    assert "private" in response["Cache-Control"]
    assert owner.get("/screenshots/999999").status_code == 404


def test_unsubmitted_screenshot_is_not_served(bot: Bot, owner: Client) -> None:
    made = create_request(URL, source_type="url")
    claim_id = bot.ok("claim_request", id=made.pk)["claim_id"]
    done = bot.upload(claim_id)
    pending = bot.ok("upload_screenshot", **bot.begin(claim_id, image_bytes()))["id"]
    assert owner.get(f"/screenshots/{done}").status_code == 404
    assert owner.get(f"/screenshots/{pending}").status_code == 404


READS = [
    "/designs/{slug}",
    "/designs/{slug}/1/design.md",
    "/designs/{slug}/1/SKILL.md",
    "/designs/{slug}/1/original/0",
    "/screenshots/{shot}",
]


@pytest.mark.parametrize("path", READS)
def test_reads_need_an_allowed_account(bot: Bot, client: Client, path: str) -> None:
    made = _submit_skill(bot)
    path = path.format(slug=made.slug, shot=made.screenshots.order_by("pk")[0].pk)
    assert client.get(path)["Location"].startswith("/kit/auth/social/sandcorp/start/?next=")
    client.force_login(user_with_sub("other-sub"))
    assert client.get(path).status_code == 403


def test_hiding_a_version(bot: Bot, owner: Client) -> None:
    first = _submit(bot)
    second = _submit(bot, name="Second 결")
    slug = first.slug
    assert (second.slug, second.version) == (slug, 2)
    page = owner.get(f"/designs/{slug}").content.decode()
    assert "Second 결" in page and f"/designs/{slug}?version=1" in page

    form = _page(owner, f"/designs/{slug}").css_first("form[data-confirm]")
    assert form is not None
    assert form.attributes["action"] == f"/designs/{slug}/2/hide"
    assert owner.get(f"/designs/{slug}/2/hide").status_code == 405
    response = owner.post(f"/designs/{slug}/2/hide")
    assert (response.status_code, response["Location"]) == (302, f"/designs/{slug}")

    page = owner.get(f"/designs/{slug}").content.decode()
    assert "Second 결" not in page and "version=2" not in page
    assert "Second 결" not in owner.get("/").content.decode()
    shot = second.screenshots.order_by("pk")[0].pk
    for path in (
        f"/designs/{slug}?version=2",
        f"/designs/{slug}/2/design.md",
        f"/designs/{slug}/2/SKILL.md",
        f"/screenshots/{shot}",
    ):
        assert owner.get(path).status_code == 404, path
    assert owner.post(f"/designs/{slug}/2/hide").status_code == 404

    response = owner.post(f"/designs/{slug}/1/hide")
    assert (response.status_code, response["Location"]) == (302, "/")
    assert owner.get(f"/designs/{slug}").status_code == 404
    assert "저장한 디자인이 없습니다." in owner.get("/").content.decode()
    assert list(Design.objects.values_list("hidden", flat=True)) == [True, True]


def test_hiding_needs_an_allowed_account_and_csrf(bot: Bot, client: Client) -> None:
    made = _submit(bot)
    path = f"/designs/{made.slug}/1/hide"
    assert client.post(path)["Location"].startswith("/kit/auth/social/sandcorp/start/?next=")
    client.force_login(user_with_sub("other-sub"))
    assert client.post(path).status_code == 403
    strict = Client(enforce_csrf_checks=True)
    strict.force_login(user_with_sub("owner-sub"))
    assert strict.post(path).status_code == 403
    made.refresh_from_db()
    assert not made.hidden


@pytest.mark.parametrize("query", ["version=9", "version=x", "version=-1", "version=" + "9" * 5000])
def test_unknown_version_is_not_found(bot: Bot, owner: Client, query: str) -> None:
    made = _submit(bot)
    assert owner.get(f"/designs/{made.slug}?{query}").status_code == 404


def _names(client: Client, query: str = "") -> list[str]:
    return [node.text() for node in _page(client, f"/?{query}").css(".card h2")]


def test_list_cards_search_and_track(bot: Bot, owner: Client) -> None:
    _submit(bot)
    skill = _submit_skill(bot)
    assert _names(owner) == ["Clean 결", "Sample 결"]
    assert _names(owner, "track=A") == ["Sample 결"]
    assert _names(owner, "track=B") == ["Clean 결"]
    assert _names(owner, "q=clean") == ["Clean 결"]
    assert _names(owner, "q=sample&track=B") == []
    assert "결과가 없습니다." in owner.get("/?q=없는말").content.decode()
    assert owner.get("/?q=%00&track=Z").status_code == 200

    card = _page(owner, "/?track=B").css_first(".card")
    assert card is not None
    assert card.css_first("a") is not None
    assert _attrs(_page(owner, "/?track=B"), ".card a", "href") == [f"/designs/{skill.slug}"]
    bars = [node.attributes["style"] for node in card.css(".bar span")]
    assert bars == [
        "width:60%;background:#ffffff",
        "width:25%;background:#f4f5f7",
        "width:10%;background:#111318",
        "width:5%;background:#2f5bea",
    ]
    text = card.text()
    for value in (skill.summary, "Inter", "8 · 12", "B"):
        assert value in text


def test_list_shows_the_latest_version(bot: Bot, owner: Client) -> None:
    _submit(bot)
    later = copy.deepcopy(valid_design())["tokens"]
    later["radius"]["values_px"] = [2]
    _submit(bot, name="Second 결", tokens=later)
    assert _names(owner) == ["Second 결"]


def test_list_shows_unfinished_requests_once_per_source(bot: Bot, owner: Client) -> None:
    _submit(bot)
    failed = create_request("https://public.example.test/other", source_type="url")
    claims.fail_request(claims.claim_request(failed.pk).claim_id, "첫 실패")
    again = create_request(failed.source, source_type="url")
    claims.claim_request(again.pk)

    states = [node.text() for node in _page(owner, "/").css(".requests .state")]
    assert states == ["진행"]  # 끝난 원천은 카드로, 나머지는 가장 새 요청 하나만
    assert not _page(owner, "/?track=B").css(".requests li")
    assert not _page(owner, "/?q=nothing").css(".requests li")
    assert DesignRequest.objects.count() == 3


def test_empty_list(owner: Client) -> None:
    assert "저장한 디자인이 없습니다." in owner.get("/").content.decode()


@pytest.mark.parametrize("stored", ["text/html", "image/svg+xml", ""])
def test_screenshot_with_unlisted_type_is_not_served(bot: Bot, owner: Client, stored: str) -> None:
    made = _submit(bot)
    shot = made.screenshots.order_by("pk")[0]
    StoredFile.objects.filter(pk=shot.file_id).update(content_type=stored)
    assert owner.get(f"/screenshots/{shot.pk}").status_code == 404


@pytest.mark.parametrize(
    ("paths", "main"),
    [
        (["a/tokens.json", "a/DESIGN.md", "a/SKILL.md"], "a/SKILL.md"),
        (["a/tokens.json", "a/design.md"], "a/design.md"),
        (["a/tokens.json", "a/theme.css"], "a/tokens.json"),
    ],
)
def test_compare_shows_only_the_main_original(
    bot: Bot, owner: Client, paths: list[str], main: str
) -> None:
    made = _submit_skill(bot)
    files = [{"path": path, "content": f"<{path}>"} for path in paths]
    Design.objects.filter(pk=made.pk).update(source={**made.source, "original_files": files})

    tree = _page(owner, f"/designs/{made.slug}")
    assert [node.text() for node in tree.css(".compare pre")] == [f"<{main}>"]
    body = tree.body.text() if tree.body else ""
    assert [path for path in paths if f"<{path}>" in body] == [main]

    tree = _page(owner, f"/designs/{made.slug}?tab=original")
    assert [node.text() for node in tree.css("pre[id]")] == [f["content"] for f in files]
    assert [node.text() for node in tree.css(".compare pre")] == [f"<{main}>"]
