"""저장된 디자인 읽기. 숨긴 판은 어느 입구에서도 보이지 않는다."""

from typing import Any

from django.db.models import Q, QuerySet
from sandcorp_kit.core.errors import NotFound

from vault.models import Design, DesignRequest

MAX_LISTED = 200


def latest_designs(query: str = "", track: str = "") -> list[Design]:
    """slug 마다 보이는 가장 새 판. 새로 만든 것부터."""
    latest = _visible().order_by("slug", "-version").distinct("slug").values("pk")
    query = query.replace("\x00", "")
    designs = Design.objects.filter(pk__in=latest).select_related("request")
    if query:
        designs = designs.filter(
            Q(name__icontains=query) | Q(summary__icontains=query) | Q(slug__icontains=query)
        )
    if track:
        designs = designs.filter(request__track=track)
    return list(designs.order_by("-created_at", "-pk")[:MAX_LISTED])


def find_design(slug: str, version: int | None = None) -> tuple[Design, list[int]]:
    """판 하나(생략하면 가장 새 것)와 보이는 판 번호들."""
    found = {d.version: d for d in _visible().filter(slug=slug).select_related("request")}
    wanted = max(found, default=0) if version is None else version
    if wanted not in found:
        raise NotFound("디자인이 없습니다.")
    return found[wanted], sorted(found)


def hide_design(slug: str, version: int) -> list[int]:
    """판 하나를 숨기고 남은 판 번호들을 돌려준다."""
    design, versions = find_design(slug, version)
    design.hidden = True
    design.save(update_fields=["hidden"])
    return [number for number in versions if number != version]


def original_files(design: Design) -> list[dict[str, Any]]:
    """원문 파일은 스킬 트랙(B)에만 있다."""
    if design.request.track != DesignRequest.Track.SKILL:
        return []
    files: list[dict[str, Any]] = design.source.get("original_files", [])
    return files


def _visible() -> QuerySet[Design]:
    return Design.objects.filter(hidden=False)
