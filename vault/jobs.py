"""주기 작업."""

from datetime import timedelta

from django.db import transaction
from sandcorp_kit.core.clock import now
from sandcorp_kit.jobs.registry import JobContext, periodic
from sandcorp_kit.storage.service import URL_EXPIRES

from vault.claims import close_abandoned
from vault.discard import discard
from vault.models import DesignRequest, Screenshot


def cleanup_files() -> int:
    """제출하지 않은 스크린샷(failed 요청 것 포함)을 지운다. 진행 중인 claim 의 것은 둔다.

    서명 PUT 이 살아 있는 것도 둔다 — 먼저 지우면 늦게 온 PUT 의 객체를 지울 행이 없다."""
    signed_before = now() - timedelta(seconds=URL_EXPIRES)
    unsubmitted = Screenshot.objects.filter(design__isnull=True, file__created_at__lt=signed_before)
    count = 0
    for request_id in sorted(set(unsubmitted.values_list("request_id", flat=True))):
        with transaction.atomic():
            request = DesignRequest.objects.select_for_update().get(pk=request_id)
            claimed = (
                request.status == DesignRequest.Status.RUNNING
                and request.claim_expires_at is not None
                and request.claim_expires_at > now()
            )
            if not claimed:
                count += discard(unsubmitted.filter(request=request))
    return count


def run_cleanup() -> dict[str, int]:
    """버려진 요청을 먼저 닫아야 그 요청의 파일까지 지워진다."""
    return {"abandoned": close_abandoned(), "deleted": cleanup_files()}


@periodic("design_vault.cleanup_files", cron="30 * * * *")
def cleanup(_: JobContext) -> object:
    return run_cleanup()
