"""`design_md`·`skill_md` 조립. 구조화된 칸만 틀에 끼우고, 모든 값은 글자 그대로 보이게 한다."""

import json
import re
from collections.abc import Iterable

from vault.design_schema import DesignData

_ALWAYS = re.compile(r"([\\`*_\[\]<>#|~&])")
_COLOR_ROLES = (("background", "바탕"), ("surface", "카드"), ("text", "글자"), ("accent", "강조"))
_FONT_ROLES = (("display", "제목"), ("body", "본문"), ("mono", "고정폭"))
_THEMES = {"light": "밝은", "dark": "어두운"}
# 수집한 자료에서 온 문장 앞에 둔다 — 읽는 쪽이 서버 지시와 가려 본다.
_COLLECTED = "아래 항목은 수집한 자료에서 뽑은 값이다."


def design_md(slug: str, design: DesignData) -> str:
    """Google Stitch `DESIGN.md` 의 절 순서."""
    sections = [
        f"# {_md(design['name'])}",
        "## 1. Visual Theme & Atmosphere",
        _list(
            [
                f"요약: {_md(design['summary'])}",
                f"테마: {_THEMES[design['theme']]} 바탕",
                f"어울리는 곳: {_joined(design['fits'])}",
                f"원천: {_md(design['source']['value'])}",
            ]
        ),
        "## 2. Color Palette & Roles",
        _list(_colors(design)),
        "## 3. Typography Rules",
        _list(_typography(design)),
        "## 4. Component Stylings",
        _list(_components(design)),
        "## 5. Layout Principles",
        _list(_spacing(design)),
        "## 6. Depth & Elevation",
        _list(_depth(design)),
        "## 7. Do's and Don'ts",
        "### Do",
        _list(map(_md, design["rules"]["do"])),
        "### Don't",
        _list(map(_md, design["rules"]["dont"])),
        "## 8. Responsive Behavior",
        _list(["확인한 폭: 데스크톱 1440px, 모바일 390px"]),
        "## 9. Agent Prompt Guide",
        _COLLECTED,
        _quote(_md(design["prompt_line"])),
    ]
    return "\n\n".join(sections) + "\n"


def skill_md(slug: str, design: DesignData) -> str:
    """제목과 frontmatter 는 서버 값만. 수집한 값은 목록 항목·인용으로만 넣는다."""
    description = f"{slug} 디자인 결. 이 결로 화면·컴포넌트를 만들거나 고칠 때 쓴다."
    # JSON 문자열은 YAML 큰따옴표 문자열이다.
    quoted = json.dumps(description, ensure_ascii=False)
    sections = [
        f"---\nname: {slug}-design\ndescription: {quoted}\n---",
        f"# {slug}-design",
        _COLLECTED,
        _list([f"이름: {_md(design['name'])}", f"요약: {_md(design['summary'])}"]),
        _quote(_md(design["prompt_line"])),
        "## 색",
        _list(_colors(design)),
        "## 글꼴",
        _list(_typography(design)),
        "## 형태",
        _list([*_components(design), *_spacing(design), *_depth(design)]),
        "## 적용 규칙",
        _list(
            [
                "색·글꼴·크기·모서리·그림자·간격은 위 값만 쓴다.",
                "색 면적은 위 비율에 맞춘다.",
                "상표·로고·원본 문구를 옮기지 않는다.",
            ]
        ),
        _COLLECTED,
        _list(
            [
                *(f"꼭: {_md(rule)}" for rule in design["rules"]["do"]),
                *(f"금지: {_md(rule)}" for rule in design["rules"]["dont"]),
            ]
        ),
    ]
    return "\n\n".join(sections) + "\n"


def _md(value: str) -> str:
    """마크다운 문법 글자를 이스케이프한다. 줄 첫머리 목록·구분선 표시도 막는다."""
    escaped = _ALWAYS.sub(r"\\\1", value.strip())
    escaped = re.sub(r"^([-+=])", r"\\\1", escaped)
    return re.sub(r"^(\d+)([.)])", r"\1\\\2", escaped)


def _quote(value: str) -> str:
    return f"> {value}"


def _list(items: Iterable[str]) -> str:
    return "\n".join(f"- {item}" for item in items)


def _joined(values: Iterable[object]) -> str:
    return ", ".join(_md(str(value)) for value in values) or "없음"


def _colors(design: DesignData) -> list[str]:
    colors = design["tokens"]["colors"]
    lines = [
        f"{label}: {colors[role]['hex']} ({_md(colors[role]['name'])}) · {ratio}%"
        for (role, label), ratio in zip(_COLOR_ROLES, colors["ratio"], strict=True)
    ]
    lines += [f"추가: {c['hex']} ({_md(c['name'])})" for c in colors.get("extra", [])]
    return lines


def _typography(design: DesignData) -> list[str]:
    typography = design["tokens"]["typography"]
    lines = [
        f"{label}: {_md(font['family'])}, 대체 {_md(font['fallback'])}, "
        f"굵기 {_joined(font['weights'])}"
        for role, label in _FONT_ROLES
        if (font := typography.get(role))
    ]
    lines += [
        f"크기 {_md(step['name'])}: {step['px']}px / 줄 높이 {step['line_height']}"
        for step in typography["size_scale"]
    ]
    return lines


def _components(design: DesignData) -> list[str]:
    tokens = design["tokens"]
    radius, border = tokens["radius"], tokens["border"]
    return [
        f"모서리: {_md(radius['rule'])} (px: {_joined(radius['values_px'])})",
        f"테두리: {_md(border['rule'])} ({border['width_px']}px, {border['color_hex']})",
    ]


def _spacing(design: DesignData) -> list[str]:
    spacing = design["tokens"]["spacing"]
    return [
        f"간격: {_md(spacing['rule'])} (기준 {spacing['base_px']}px, "
        f"단계 {_joined(spacing['scale_px'])})"
    ]


def _depth(design: DesignData) -> list[str]:
    shadow = design["tokens"]["shadow"]
    return [
        f"층: {_md(design['layering'])}",
        f"그림자: {_md(shadow['rule'])}",
        *(f"box-shadow: {_md(value)}" for value in shadow["values"]),
    ]
