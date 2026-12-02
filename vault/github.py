"""GitHub 저장소에서 스킬 폴더 찾기(공개 API, 자격증명 없음)."""

import re
import urllib.parse
from dataclasses import dataclass

from sandcorp_kit.core.outbound import Limits, OutboundFailed, OutboundRefused

from vault.inputs import InputRefused
from vault.outbound import transmitter

_API = "https://api.github.com"
_LIMITS = Limits(3.0, 10.0, 5 * 1024 * 1024, 0)
_SKILL_FILES = ("skill.md", "design.md")
_NAME = re.compile(r"[A-Za-z0-9_.-]{1,100}")
MAX_SKILLS = 100


@dataclass(frozen=True)
class Repository:
    owner: str
    name: str
    ref: str  # 주소에 없으면 HEAD
    path: str

    def folder_url(self, folder: str) -> str:
        base = f"https://github.com/{self.owner}/{self.name}"
        if not folder:
            return base
        return f"{base}/tree/{urllib.parse.quote(self.ref)}/{urllib.parse.quote(folder)}"


def parse_repository(url: str) -> Repository | None:
    """`owner/repo[/tree|blob/ref]/path` 꼴이 아니면 None."""
    path = urllib.parse.urlsplit(url).path
    segments = [urllib.parse.unquote(part) for part in path.split("/") if part]
    if len(segments) < 2:
        return None
    owner, name, *rest = segments
    name = name.removesuffix(".git")
    if not all(_NAME.fullmatch(part) and part not in (".", "..") for part in (owner, name)):
        return None
    ref = "HEAD"
    if len(rest) >= 2 and rest[0] in ("tree", "blob"):
        ref, rest = rest[1], rest[2:]
    if ref in (".", "..") or any(part in (".", "..") or "/" in part for part in rest):
        return None
    return Repository(owner, name, ref, "/".join(rest))


def skill_folders(repository: Repository) -> list[str]:
    """주소의 경로 아래에서 SKILL.md·DESIGN.md 가 든 폴더들(저장소 루트는 빈 문자열)."""
    ref = urllib.parse.quote(repository.ref, safe="")
    url = f"{_API}/repos/{repository.owner}/{repository.name}/git/trees/{ref}?recursive=1"
    try:
        reply = transmitter("github", origins=[_API], limits=_LIMITS).fetch(
            url, headers={"Accept": "application/vnd.github+json", "User-Agent": "design-vault"}
        )
        if reply.status != 200:
            raise _unreadable()
        body = reply.json()
    except (OutboundRefused, OutboundFailed) as error:
        raise _unreadable() from error
    tree = body.get("tree") if isinstance(body, dict) else None
    if not isinstance(body, dict) or not isinstance(tree, list):
        raise _unreadable()
    folders = set()
    for entry in tree:
        if not isinstance(entry, dict) or entry.get("type") != "blob":
            continue
        found = str(entry.get("path", ""))
        folder, _, filename = found.rpartition("/")
        inside = not repository.path or f"{found}/".startswith(f"{repository.path}/")
        if inside and filename.lower() in _SKILL_FILES:
            folders.add(folder)
    if body.get("truncated") and not folders:
        raise _unreadable()
    return sorted(folders)[:MAX_SKILLS]


def _unreadable() -> InputRefused:
    return InputRefused("저장소를 읽을 수 없습니다.", fields={"url": ["github"]})
