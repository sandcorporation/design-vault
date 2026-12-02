"""주기 작업."""

from django.db import transaction
from sandcorp_kit.core.clock import now
from sandcorp_kit.jobs.registry import JobContext, periodic

from vault.discard import discard
from vault.models import DesignRequest, Screenshot


def cleanup_files() -> int:
    """제출하지 않은 스크린샷(failed 요청 것 포함)을 지운다. 진행 중인 claim 의 것은 둔다."""
    unsubmitted = Screenshot.objects.filter(design__isnull=True)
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
                count += discard(request.screenshots.filter(design__isnull=True))
    return count


@periodic("design_vault.cleanup_files", cron="30 4 * * *")
def cleanup(_: JobContext) -> object:
    return {"deleted": cleanup_files()}
