import json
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
    description = json.loads(description_line.removeprefix("description: "))
    assert design["summary"] in description
    for text in (body, document):
        assert "<b>" not in text
        assert "<script>" not in text
        assert "[x](y)" not in text
        assert "```" not in text
        assert "\n- ---\n" not in text
        assert "\n- 1. " not in text
        assert "\n- > " not in text
