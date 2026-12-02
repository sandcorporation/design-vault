"""스키마를 통과하는 가짜 디자인."""

import copy
from typing import Any

_BASE: dict[str, Any] = {
    "name": "Sample 결",
    "source": {
        "type": "url",
        "value": "https://public.example.test/",
        "pages": ["https://public.example.test/", "https://public.example.test/pricing"],
    },
    "theme": "light",
    "summary": "차분한 단색 바탕에 파란 강조",
    "tokens": {
        "colors": {
            "background": {"hex": "#ffffff", "name": "paper"},
            "surface": {"hex": "#f4f5f7", "name": "mist"},
            "text": {"hex": "#111318", "name": "ink"},
            "accent": {"hex": "#2f5bea", "name": "cobalt"},
            "ratio": [60, 25, 10, 5],
            "extra": [{"hex": "#16a34a", "name": "success"}],
        },
        "typography": {
            "display": {"family": "Inter", "fallback": "sans-serif", "weights": [600, 700]},
            "body": {"family": "Inter", "fallback": "sans-serif", "weights": [400]},
            "mono": {"family": "JetBrains Mono", "fallback": "monospace", "weights": [400]},
            "size_scale": [
                {"name": "display", "px": 48, "line_height": 1.1},
                {"name": "title", "px": 24, "line_height": 1.3},
                {"name": "body", "px": 16, "line_height": 1.6},
            ],
        },
        "radius": {"rule": "카드는 12, 버튼은 8", "values_px": [8, 12]},
        "shadow": {"rule": "카드에만 옅게", "values": ["0 1px 2px rgba(0,0,0,0.06)"]},
        "border": {"rule": "1px 옅은 선", "width_px": 1, "color_hex": "#e5e7eb"},
        "spacing": {"rule": "8의 배수", "base_px": 8, "scale_px": [8, 16, 24, 48]},
    },
    "layering": "평평한 바탕 위에 카드 한 층",
    "rules": {"do": ["여백을 넉넉히 둔다"], "dont": ["강조색을 넓게 칠하지 않는다"]},
    "fits": ["SaaS 랜딩", "대시보드"],
    "prompt_line": "흰 바탕, 옅은 카드, 코발트 강조, Inter",
    "example_html": "<!doctype html><title>Sample</title><h1>Sample</h1>",
    "screenshots": [1, 2, 3, 4],
}


def valid_design(source_type: str = "url") -> dict[str, Any]:
    design = copy.deepcopy(_BASE)
    if source_type == "skill":
        design["source"] = {
            "type": "skill",
            "value": "https://github.com/example/skills/tree/main/clean",
            "pages": ["https://github.com/example/skills/tree/main/clean"],
            "license": "MIT",
            "original_files": [{"path": "SKILL.md", "content": "# Clean\n"}],
        }
    elif source_type == "repo":
        design["source"] = {
            "type": "repo",
            "value": "https://github.com/example/site",
            "pages": ["https://github.com/example/site"],
        }
    return design
