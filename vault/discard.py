"""제출하지 않은 스크린샷 버리기 — 행과 저장된 객체를 함께 지운다."""

from django.db import transaction
from django.db.models import QuerySet
from sandcorp_kit.storage.service import discard_file

from vault.models import Screenshot


def discard(screenshots: QuerySet[Screenshot]) -> int:
    count = 0
    for shot in screenshots.select_related("file"):
        with transaction.atomic():
            stored = shot.file
            shot.delete()
            discard_file(stored)
        count += 1
    return count
