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


def can_resend(request: DesignRequest) -> bool:
    """대기 지연이고 다시 보내기가 남았다. 처음 알림은 보내지 못했어도 한 번으로 센다."""
    return request.delayed and max(request.webhook_attempts, 1) <= MAX_RESENDS


def notify(request_id: int) -> bool:
    """새 요청을 처음 알린다. 실패해도 요청은 queued 로 남는다."""
    _reserve(request_id, again=False)
    return _post(request_id)


def resend(request_id: int) -> bool:
    """대기 지연 요청을 다시 알린다."""
    _reserve(request_id, again=True)
    return _post(request_id)


def _reserve(request_id: int, *, again: bool) -> None:
    """보내도 되는지 보고, 보내기 전에 횟수를 센다(처음 한 번 + 다시 보내기 3번)."""
    with transaction.atomic():
        request = DesignRequest.objects.select_for_update().filter(pk=request_id).first()
        if request is None:
            raise NotFound("요청이 없습니다.")
        if request.status != DesignRequest.Status.QUEUED:
            raise ResendRefused("대기 중인 요청만 보낼 수 있습니다.")
        if again and not request.delayed:
            raise ResendRefused("대기 지연 요청만 다시 보낼 수 있습니다.")
        if again and not can_resend(request):
            raise ResendRefused("다시 보내기는 3번까지입니다.")
        if not again and request.webhook_attempts:
            raise ResendRefused("이미 알린 요청입니다.")
        request.webhook_attempts = max(request.webhook_attempts, 1) + 1 if again else 1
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
