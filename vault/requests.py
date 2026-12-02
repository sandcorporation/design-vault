"""디자인 요청 만들기."""

from django.db import IntegrityError, transaction
from sandcorp_kit.core.errors import Conflict

from vault.inputs import InputRefused, check_input_url
from vault.models import DesignRequest
from vault.sources import source_key

MAX_LISTED = 200
_ACTIVE = (DesignRequest.Status.QUEUED, DesignRequest.Status.RUNNING)
_REPOSITORY_TYPES = (DesignRequest.SourceType.REPO, DesignRequest.SourceType.SKILL)


class DuplicateRequest(Conflict):
    code = "duplicate_request"


def unfinished_requests(query: str = "", track: str = "") -> list[DesignRequest]:
    """원천마다 가장 새 요청 가운데 아직 디자인이 되지 않은 것."""
    latest = (
        DesignRequest.objects.order_by("source_key", "-created_at", "-pk")
        .distinct("source_key")
        .values("pk")
    )
    found = DesignRequest.objects.filter(pk__in=latest).exclude(status=DesignRequest.Status.READY)
    if query:
        found = found.filter(source__icontains=query.replace("\x00", ""))
    if track:
        found = found.filter(track=track)
    return list(found.order_by("-created_at", "-pk")[:MAX_LISTED])


def create_request(url: str, *, source_type: str, requested_by: str = "") -> DesignRequest:
    if source_type not in DesignRequest.SourceType.values:
        raise InputRefused("종류를 골라 주세요.", fields={"source_type": ["choice"]})
    check_input_url(url)
    key = source_key(url)
    if source_type in _REPOSITORY_TYPES and not key.startswith("github:"):
        raise InputRefused("GitHub 저장소 주소가 아닙니다.", fields={"url": ["repository"]})
    skill = source_type == DesignRequest.SourceType.SKILL
    try:
        with transaction.atomic():
            return DesignRequest.objects.create(
                track=DesignRequest.Track.SKILL if skill else DesignRequest.Track.COPY,
                source_type=source_type,
                source=url,
                source_key=key,
                requested_by=requested_by,
            )
    except IntegrityError as error:
        if DesignRequest.objects.filter(source_key=key, status__in=_ACTIVE).exists():
            raise DuplicateRequest("이미 처리 중인 원천입니다.") from error
        raise
