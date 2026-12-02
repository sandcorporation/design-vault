"""디자인 규격 검사. 정본은 `spec/design.schema.json`, 여기는 스키마로 못 적는 규칙을 더한다."""

import json
import math
from collections.abc import Iterable, Iterator
from functools import cache
from typing import Any, cast

from django.conf import settings
from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError
from sandcorp_kit.core.errors import Rejected

from vault.htmlcheck import example_html_violations
from vault.inputs import check_input_url

# 스키마를 통과한 JSON 문서. 값의 타입은 스키마가 정한다.
type DesignData = dict[str, Any]

MAX_ORIGINAL_BYTES = 200 * 1024
# 원문 파일 content 합 + example_html. 키트 `/mcp` 본문 상한(1MB)에서 나머지 칸의 몫을 남긴다.
MAX_SENT_BYTES = 800 * 1024
_MAX_REPORTED = 20
_REQUIRED_SHOTS = {
    "A": ("original.desktop", "original.mobile", "example.desktop", "example.mobile"),
    "B": ("example.desktop", "example.mobile"),
}


class DesignRejected(Rejected):
    code = "design_rejected"


def validate_design(payload: object) -> DesignData:
    """제출된 디자인을 검사해 돌려준다. 모든 입구가 이 함수를 거친다."""
    errors: dict[str, list[str]] = {}
    for error in _validator().iter_errors(payload):
        for path, code in _describe(error):
            errors.setdefault(path, []).append(code)
        if len(errors) >= _MAX_REPORTED:
            break
    if errors or not isinstance(payload, dict):
        raise _rejected(errors or {"design": ["type"]})

    for path, code in _unstorable(payload):
        errors.setdefault(path, []).append(code)
    if errors:
        raise _rejected(errors)

    if sum(payload["tokens"]["colors"]["ratio"]) != 100:
        errors["tokens.colors.ratio"] = ["sum"]
    originals = payload["source"].get("original_files", [])
    texts = [original["content"] for original in originals] + [payload["example_html"]]
    if sum(map(sent_bytes, texts)) > MAX_SENT_BYTES:
        errors["source.original_files"] = ["total_size"]
    for index, original in enumerate(originals):
        if len(original["content"].encode()) > MAX_ORIGINAL_BYTES:
            errors[f"source.original_files.{index}.content"] = ["size"]
    if violations := example_html_violations(payload["example_html"]):
        errors["example_html"] = violations
    if errors:
        raise _rejected(errors)

    check_input_url(payload["source"]["value"], field="source.value")
    for index, page in enumerate(payload["source"]["pages"]):
        check_input_url(page, field=f"source.pages.{index}")
    return payload


def sent_bytes(text: str) -> int:
    """UTF-8 JSON 으로 보낼 때 글이 차지하는 바이트(따옴표 제외, `\\n` 같은 이스케이프 포함)."""
    return len(json.dumps(text, ensure_ascii=False).encode()) - 2


def missing_screenshots(track: str, have: Iterable[tuple[str, str, int]]) -> list[str]:
    """`(kind, viewport, page)` 목록에서 빠진 필수 스크린샷. 원본은 첫 화면(page 0)이어야 한다."""
    found = {f"{kind}.{viewport}" for kind, viewport, page in have if page == 0}
    return [shot for shot in _REQUIRED_SHOTS[track] if shot not in found]


@cache
def _validator() -> Draft202012Validator:
    schema = json.loads((settings.BASE_DIR / "spec" / "design.schema.json").read_text())
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def _describe(error: ValidationError) -> Iterator[tuple[str, str]]:
    path = ".".join(str(part) for part in error.absolute_path)
    if error.validator == "required" and isinstance(error.instance, dict):
        for name in cast(list[str], error.validator_value):
            if name not in error.instance:
                yield f"{path}.{name}".lstrip("."), "required"
        return
    yield path or "design", str(error.validator)


def _unstorable(value: object, path: str = "") -> Iterator[tuple[str, str]]:
    """DB 에 담을 수 없는 값(NUL·짝 없는 대리 문자·무한대). 깊이는 스키마가 이미 묶었다."""
    if isinstance(value, str):
        if "\x00" in value or any("\ud800" <= char <= "\udfff" for char in value):
            yield path, "characters"
    elif isinstance(value, float):
        if not math.isfinite(value):
            yield path, "number"
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from _unstorable(item, f"{path}.{key}".lstrip("."))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _unstorable(item, f"{path}.{index}")


def _rejected(errors: dict[str, list[str]]) -> DesignRejected:
    return DesignRejected("디자인이 규격과 다릅니다.", fields=errors)
