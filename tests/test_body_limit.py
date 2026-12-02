"""가장 큰 유효 설계가 실제 `/mcp` 로 들어가야 한다."""

import json
from typing import Any

import pytest
from sandcorp_kit.mcp import conf as mcp_conf

from tests.bot import Bot
from tests.designs import valid_design
from vault.design_schema import MAX_SENT_BYTES, DesignRejected, sent_bytes, validate_design
from vault.models import Design
from vault.requests import create_request

SKILL = "https://github.com/example/skills/tree/main/clean"
_LINE = '가나다 "따옴표" \\\n'  # 따옴표·역슬래시·개행은 JSON 에서 늘어난다


def _filler(size: int) -> str:
    """JSON 문자열로 적으면 정확히 `size` 바이트가 되는 글."""
    text = _LINE * (size // sent_bytes(_LINE))
    return text + "a" * (size - sent_bytes(text))


def _largest(extra: int = 0) -> dict[str, Any]:
    def long(length: int) -> str:
        return "가" * length

    design = valid_design("skill")
    head = "<!doctype html><p>"
    design["example_html"] = head + "a" * (100 * 1024 - len(head))
    left = MAX_SENT_BYTES - sent_bytes(design["example_html"]) + extra
    sizes = [left // 5] * 4 + [left - left // 5 * 4]
    design["source"]["original_files"] = [
        {"path": f"{index}/" + long(198), "content": _filler(size)}
        for index, size in enumerate(sizes)
    ]
    page = f"{SKILL}/" + "p" * (1500 - len(SKILL) - 1)
    design["source"]["pages"] = [page] * 4
    design["source"]["license"] = long(100)
    design["name"] = long(60)
    design["summary"] = long(60)
    design["layering"] = long(120)
    design["prompt_line"] = long(200)
    design["fits"] = [long(40)] * 5
    design["rules"] = {"do": [long(120)] * 5, "dont": [long(120)] * 5}
    design["tokens"]["colors"]["extra"] = [{"hex": "#000000", "name": long(40)}] * 6
    design["tokens"]["shadow"]["values"] = [long(200)] * 8
    return design


def test_schema_states_the_total_limit(settings: Any) -> None:
    schema = (settings.BASE_DIR / "spec" / "design.schema.json").read_text()
    docs = (settings.BASE_DIR / "docs" / "operations.md").read_text()
    assert str(MAX_SENT_BYTES) in schema
    assert str(MAX_SENT_BYTES) in docs
    assert MAX_SENT_BYTES == 800 * 1024 < mcp_conf.MAX_BODY


@pytest.mark.django_db
def test_largest_valid_skill_design_fits_mcp_body(bot: Bot) -> None:
    made = create_request(SKILL, source_type="skill")
    claim_id = bot.ok("claim_request", id=made.pk)["claim_id"]
    design = _largest()
    design["screenshots"] = bot.shots(claim_id, kinds=("example",))
    sent = json.dumps({"claim_id": claim_id, "design": design}, ensure_ascii=False).encode()
    assert MAX_SENT_BYTES < len(sent) < mcp_conf.MAX_BODY - 1024
    bot.ok("submit_design", claim_id=claim_id, design=design)
    assert Design.objects.count() == 1


def test_over_the_total_limit_is_refused() -> None:
    validate_design(_largest())
    with pytest.raises(DesignRejected) as refused:
        validate_design(_largest(extra=1))
    assert refused.value.fields == {"source.original_files": ["total_size"]}
