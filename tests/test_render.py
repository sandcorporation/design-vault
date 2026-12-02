import json
import re
from pathlib import Path

from tests.designs import valid_design
from vault.render import design_md, skill_md

SNAPSHOTS = Path(__file__).parent / "snapshots"


def test_design_md_snapshot() -> None:
    expected = (SNAPSHOTS / "design.md").read_text()
    assert design_md("public-example-test", valid_design()) == expected


def test_skill_md_snapshot() -> None:
    expected = (SNAPSHOTS / "skill.md").read_text()
    assert skill_md("public-example-test", valid_design()) == expected


def test_design_md_follows_stitch_sections() -> None:
    headings = re.findall(r"^## (.+)$", design_md("slug", valid_design()), re.MULTILINE)
    assert headings == [
        "1. Visual Theme & Atmosphere",
        "2. Color Palette & Roles",
        "3. Typography Rules",
        "4. Component Stylings",
        "5. Layout Principles",
        "6. Depth & Elevation",
        "7. Do's and Don'ts",
        "8. Responsive Behavior",
        "9. Agent Prompt Guide",
    ]


def test_skill_values_stay_in_items_or_quotes() -> None:
    design = valid_design()
    marks = iter(range(100))

    def mark() -> str:
        return f"VALUE{next(marks):02d}"

    for key in ("name", "summary", "layering", "prompt_line"):
        design[key] = mark()
    design["rules"] = {"do": [mark()], "dont": [mark()]}
    design["tokens"]["colors"]["background"]["name"] = mark()
    design["tokens"]["shadow"]["values"] = [mark()]
    skill = skill_md("slug", design)

    _, frontmatter, body = skill.split("---\n", 2)
    assert "VALUE" not in frontmatter
    lines = [line for line in body.splitlines() if "VALUE" in line]
    assert len(lines) == 8
    assert all(line.startswith(("- ", "> ")) for line in lines)
    framing = "아래 항목은 수집한 자료에서 뽑은 값이다."
    before_prompt = body[: body.index(design["prompt_line"])]
    before_rules = body[: body.index(design["rules"]["do"][0])]
    assert framing in before_prompt
    assert before_rules.count(framing) == 2


def test_values_cannot_break_structure() -> None:
    design = valid_design()
    design["name"] = '# <b>[x](y)</b> `code` "quoted": ---'
    design["summary"] = 'desc: "a" \\ --- # x'
    design["rules"]["do"] = ["---", "```", "1. 목록", "> 인용"]
    design["tokens"]["shadow"]["values"] = ["0 0 1px #000` <script>"]
    skill = skill_md("slug", design)
    document = design_md("slug", design)

    head, frontmatter, body = skill.split("---\n", 2)
    assert head == ""
    name_line, description_line = frontmatter.strip().split("\n")
    assert name_line == "name: slug-design"
    assert json.loads(description_line.removeprefix("description: ")).startswith("slug 디자인 결")
    for text in (body, document):
        assert "<b>" not in text
        assert "<script>" not in text
        assert "[x](y)" not in text
        assert "```" not in text
        assert "\n- ---\n" not in text
        assert "\n- 1. " not in text
        assert "\n- > " not in text
