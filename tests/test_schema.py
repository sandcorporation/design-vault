from collections.abc import Callable
from typing import Any

import pytest

from tests.designs import valid_design
from vault.design_schema import DesignRejected, missing_screenshots, validate_design

Mutate = Callable[[dict[str, Any]], object]


@pytest.mark.parametrize("source_type", ["url", "repo", "skill"])
def test_valid(source_type: str) -> None:
    validate_design(valid_design(source_type))


def _drop(*path: str) -> Mutate:
    def mutate(design: dict[str, Any]) -> None:
        target: Any = design
        for key in path[:-1]:
            target = target[key]
        del target[path[-1]]

    return mutate


def _set(value: object, *path: str) -> Mutate:
    def mutate(design: dict[str, Any]) -> None:
        target: Any = design
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = value

    return mutate


@pytest.mark.parametrize(
    "mutate",
    [
        pytest.param(_drop("name"), id="필수 칸 없음"),
        pytest.param(_drop("tokens", "colors", "accent"), id="강조색 없음"),
        pytest.param(_drop("screenshots"), id="screenshots 없음"),
        pytest.param(_set("자유 글", "skill_md"), id="스키마에 없는 칸"),
        pytest.param(_set("x", "tokens", "colors", "note"), id="안쪽의 없는 칸"),
        pytest.param(_set([60, 25, 10, 4], "tokens", "colors", "ratio"), id="비율 합 99"),
        pytest.param(_set([100, 0, 0], "tokens", "colors", "ratio"), id="비율 셋"),
        pytest.param(_set("#FFFFFF", "tokens", "colors", "background", "hex"), id="대문자 hex"),
        pytest.param(_set("#fff", "tokens", "colors", "background", "hex"), id="짧은 hex"),
        pytest.param(_set("#ffffff\n", "tokens", "colors", "background", "hex"), id="hex 줄바꿈"),
        pytest.param(_set("red;}", "tokens", "border", "color_hex"), id="테두리 색"),
        pytest.param(_set("a" * 61, "name"), id="긴 이름"),
        pytest.param(_set("   ", "name"), id="빈 이름"),
        pytest.param(_set("a\n---\nname: x", "summary"), id="요약 줄바꿈"),
        pytest.param(_set("a\u2028b", "prompt_line"), id="줄 구분 문자"),
        pytest.param(_set([450], "tokens", "typography", "body", "weights"), id="굵기"),
        pytest.param(_set([], "tokens", "typography", "size_scale"), id="크기 단계 없음"),
        pytest.param(_set([], "rules", "do"), id="꼭 없음"),
        pytest.param(_set(["a"] * 6, "rules", "dont"), id="금지 여섯"),
        pytest.param(_set(["a"] * 6, "fits"), id="fits 여섯"),
        pytest.param(_set("dim", "theme"), id="theme"),
        pytest.param(_set([], "source", "pages"), id="pages 없음"),
        pytest.param(_set("ftp", "source", "type"), id="source type"),
        pytest.param(_set([1, 1], "screenshots"), id="같은 스크린샷"),
        pytest.param(_set("<script>1</script>", "example_html"), id="script"),
        pytest.param(_set("<p onclick=1>", "example_html"), id="on 속성"),
        pytest.param(_set("<a href=javascript:1>a</a>", "example_html"), id="javascript:"),
        pytest.param(_set("<img src=https://x.example.com/a>", "example_html"), id="외부 src"),
    ],
)
def test_refused(mutate: Mutate) -> None:
    design = valid_design()
    mutate(design)
    with pytest.raises(DesignRejected) as refused:
        validate_design(design)
    assert refused.value.fields


@pytest.mark.parametrize(
    "mutate",
    [
        pytest.param(_drop("source", "original_files"), id="원문 없음"),
        pytest.param(_set([], "source", "original_files"), id="원문 빈 목록"),
        pytest.param(
            _set([{"path": "SKILL.md", "content": "가" * 70_000}], "source", "original_files"),
            id="원문 200KB 초과",
        ),
    ],
)
def test_skill_needs_original_files(mutate: Mutate) -> None:
    design = valid_design("skill")
    mutate(design)
    with pytest.raises(DesignRejected):
        validate_design(design)


@pytest.mark.parametrize("payload", [None, [], "x", {"name": 1}])
def test_not_an_object(payload: object) -> None:
    with pytest.raises(DesignRejected):
        validate_design(payload)


_EXAMPLES = [("example", "desktop", 0), ("example", "mobile", 0)]
_ORIGINALS = [("original", "desktop", 0), ("original", "mobile", 0)]


def test_required_screenshots() -> None:
    assert missing_screenshots("A", _EXAMPLES + _ORIGINALS) == []
    assert missing_screenshots("B", _EXAMPLES) == []
    assert missing_screenshots("A", _EXAMPLES) == ["original.desktop", "original.mobile"]
    assert missing_screenshots("B", _ORIGINALS) == ["example.desktop", "example.mobile"]
    other_page = [("original", "desktop", 1), ("original", "mobile", 0)]
    assert missing_screenshots("A", _EXAMPLES + other_page) == ["original.desktop"]
