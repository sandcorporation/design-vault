import pytest

from vault.sources import slug_base, source_key


@pytest.mark.parametrize(
    ("url", "key"),
    [
        ("https://WWW.Example.test/", "example.test"),
        ("https://example.test/Pricing/?utm=1#top", "example.test/pricing"),
        ("https://example.test:443/a//", "example.test/a"),
        ("https://github.com/Example/Site-Repo", "github:example/site-repo"),
        ("https://www.github.com/example/repo.git", "github:example/repo"),
        ("https://github.com/example/repo/tree/main/skills/One", "github:example/repo/skills/one"),
        (
            "https://github.com/example/repo/blob/v1/skills/one/SKILL.md?raw=1",
            "github:example/repo/skills/one/skill.md",
        ),
        ("https://github.com/example/repo/tree/main", "github:example/repo"),
        ("https://github.com/example", "github.com/example"),
    ],
)
def test_source_key(url: str, key: str) -> None:
    assert source_key(url) == key


@pytest.mark.parametrize(
    ("key", "base"),
    [
        ("example.test", "example-test"),
        ("github:example/repo/skills/one", "example-repo-skills-one"),
        ("example.test/" + "x" * 200, "example-test-" + "x" * 35),
        ("한글.test/---", "test"),
        ("한글", "design"),
    ],
)
def test_slug_base(key: str, base: str) -> None:
    assert slug_base(key) == base
    assert len(slug_base(key)) <= 48
