"""claim 과 fencing. 봇의 모든 쓰기는 `fenced` 하나를 거친다."""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta

from django.db import transaction
from django.db.models import Q
from sandcorp_kit.core.clock import now
from sandcorp_kit.core.errors import Conflict, NotFound

from vault.discard import discard
from vault.models import REQUEST_STATES, DesignRequest

CLAIM_TTL = timedelta(minutes=15)
CLAIM_LIMIT = timedelta(minutes=60)
# 마지막 claim 이 만료되고 이만큼 아무도 다시 집지 않으면 버려진 것으로 본다.
ABANDON_AFTER = timedelta(minutes=60)
ABANDONED_ERROR = "처리 시간 초과"


class ClaimRefused(Conflict):
    code = "claim_refused"


class StaleClaim(Conflict):
    code = "stale_claim"


def claimable(at: datetime) -> Q:
    """지금 집을 수 있는 것: queued, 또는 claim 이 만료된 running. 목록과 claim 이 함께 쓴다."""
    expired = Q(claim_expires_at__isnull=True) | Q(claim_expires_at__lte=at)
    return Q(status=DesignRequest.Status.QUEUED) | (
        Q(status=DesignRequest.Status.RUNNING) & expired
    )


def claim_request(request_id: int) -> DesignRequest:
    """queued 또는 만료된 running 을 새 claim_id 로 집는다."""
    with transaction.atomic():
        request = DesignRequest.objects.select_for_update().filter(pk=request_id).first()
        if request is None:
            raise NotFound("요청이 없습니다.")
        at = now()
        if not DesignRequest.objects.filter(claimable(at), pk=request.pk).exists():
            raise ClaimRefused("집을 수 없는 요청입니다.")
        edge = "claim"
        if request.status == DesignRequest.Status.RUNNING:
            edge = "reclaim"
            # 앞 claim 이 올린 것은 이어 쓰지 않는다
            discard(request.screenshots.filter(design__isnull=True))
        _move(
            request,
            edge,
            claim_id=str(uuid.uuid4()),
            claimed_at=at,
            claim_expires_at=at + CLAIM_TTL,
            updated_at=at,
        )
    return request


@contextmanager
def fenced(claim_id: str) -> Iterator[DesignRequest]:
    """지금 claim 이 맞고 만료 전인 요청을 잠근 채 넘긴다. 아니면 `stale_claim`."""
    with transaction.atomic():
        request = None
        if claim_id:
            request = DesignRequest.objects.select_for_update().filter(claim_id=claim_id).first()
        if request is None or request.status != DesignRequest.Status.RUNNING or _expired(request):
            raise StaleClaim("지금 claim 이 아닙니다.")
        yield request


def extend_claim(claim_id: str) -> DesignRequest:
    """만료를 15분 늘린다. 처음 집은 때부터 60분을 넘지 않는다."""
    with fenced(claim_id) as request:
        assert request.claimed_at is not None and request.claim_expires_at is not None
        request.claim_expires_at = min(
            request.claim_expires_at + CLAIM_TTL, request.claimed_at + CLAIM_LIMIT
        )
        request.updated_at = now()
        request.save(update_fields=["claim_expires_at", "updated_at"])
    return request


def fail_request(claim_id: str, reason: str) -> DesignRequest:
    with fenced(claim_id) as request:
        finish(request, "fail", error=reason)
    return request


def close_abandoned() -> int:
    """버려진 running 을 failed 로 닫는다. 그래야 같은 원천을 다시 요청할 수 있다."""
    with transaction.atomic():
        abandoned = DesignRequest.objects.select_for_update().filter(
            status=DesignRequest.Status.RUNNING, claim_expires_at__lte=now() - ABANDON_AFTER
        )
        closed = list(abandoned.order_by("pk"))
        for request in closed:
            finish(request, "fail", error=ABANDONED_ERROR)
    return len(closed)


def finish(request: DesignRequest, edge: str, *, error: str = "") -> None:
    """요청 행을 잠근 채 끝 상태로 옮기고 claim 을 닫는다."""
    _move(request, edge, error=error, claim_id="", claim_expires_at=None, updated_at=now())


def _expired(request: DesignRequest) -> bool:
    return request.claim_expires_at is None or request.claim_expires_at <= now()


def _move(request: DesignRequest, edge: str, **fields: object) -> None:
    REQUEST_STATES.transition_or_raise(
        DesignRequest.objects, request.pk, edge, guard=None, **fields
    )
    REQUEST_STATES.mirror(request, edge, **fields)
