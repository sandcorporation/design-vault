"""원천 주소를 같은 원천끼리 묶는 키와, 거기서 나오는 slug."""

import re
import urllib.parse

_SLUG_LENGTH = 48
_GITHUB = "github.com"
_PREFIX = "github:"


def source_key(url: str) -> str:
    """소문자, 스킴·`www.`·끝 `/`·쿼리·조각 제거. GitHub 는 `github:owner/repo[/path]`."""
    parts = urllib.parse.urlsplit(url)
    host = (parts.hostname or "").removesuffix(".").removeprefix("www.")
    segments = [segment for segment in parts.path.lower().split("/") if segment]
    if host == _GITHUB and len(segments) >= 2:
        owner, repo, *rest = segments
        if rest[:1] in (["tree"], ["blob"]):
            rest = rest[2:]  # 그 뒤 첫 마디는 가지·태그 이름이다
        return _PREFIX + "/".join([owner, repo.removesuffix(".git"), *rest])
    return "/".join([host, *segments])


def site(key: str) -> str:
    """원천 키에서 같은 사이트를 가르는 앞부분: 도메인, GitHub 는 저장소."""
    return "/".join(key.split("/")[: 2 if key.startswith(_PREFIX) else 1])


def slug_base(key: str) -> str:
    words = re.sub(r"[^a-z0-9]+", "-", key.removeprefix(_PREFIX).lower()).strip("-")
    return words[:_SLUG_LENGTH].rstrip("-") or "design"
