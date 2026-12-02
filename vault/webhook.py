"""새 요청을 알리는 웹훅. 보내기·다시 보내기는 `_reserve` 하나를 거친다."""

import logging

from django.conf import settings
from django.db import transaction
from sandcorp_kit.core.clock import now
from sandcorp_kit.core.errors import Conflict, NotFound
from sandcorp_kit.core.outbound import Limits, OutboundFailed, OutboundRefused, parse

from vault.models import DesignRequest
from vault.outbound import transmitter

MAX_RESENDS = 3
_LIMITS = Limits(2.0, 5.0, 64 * 1024, 0)
logger = logging.getLogger(__name__)


class ResendRefused(Conflict):
    code = "resend_refused"


def notify(request_id: int) -> bool:
    """대기 중인 요청을 알린다. 실패해도 요청은 queued 로 남는다."""
    _reserve(request_id)
    return _post(request_id)


def _reserve(request_id: int) -> None:
    """보내기 전에 횟수를 센다(처음 한 번 + 다시 보내기 3번)."""
    with transaction.atomic():
        request = DesignRequest.objects.select_for_update().filter(pk=request_id).first()
        if request is None:
            raise NotFound("요청이 없습니다.")
        if request.status != DesignRequest.Status.QUEUED:
            raise ResendRefused("대기 중인 요청만 보낼 수 있습니다.")
        if request.webhook_attempts > MAX_RESENDS:
            raise ResendRefused("다시 보내기는 3번까지입니다.")
        request.webhook_attempts += 1
        request.webhook_sent_at = now()
        request.save(update_fields=["webhook_attempts", "webhook_sent_at"])


def _post(request_id: int) -> bool:
    # 주소에는 비밀이 들어 있을 수 있어 기록하지 않는다.
    url = settings.DESIGNER_WEBHOOK_URL
    if not url:
        logger.warning("웹훅 주소가 없다 request=%s", request_id)
        return False
    try:
        sender = transmitter("designer-webhook", origins=[parse(url).origin], limits=_LIMITS)
        reply = sender.fetch(
            url, method="POST", json={"kind": "design-vault", "request_id": request_id}
        )
    except (OutboundRefused, OutboundFailed) as error:
        logger.warning("웹훅 발송 실패 request=%s reason=%s", request_id, error.reason)
        return False
    if not 200 <= reply.status < 300:
        logger.warning("웹훅 발송 실패 request=%s status=%s", request_id, reply.status)
        return False
    return True
