"""목록 카드용 작은 판. 처음 요청 때 만들어 키트 storage 에 두고 다시 쓴다.

원본 파일은 불변이라 한 번 만든 판은 바뀌지 않는다. 첫 요청이 겹치면 같은 내용의 판이 둘 생길 수
있고, 어느 것을 내도 같다.
"""

import io

from PIL import Image
from sandcorp_kit.storage import service as storage
from sandcorp_kit.storage.models import StoredFile

from vault.screenshots import THUMBNAIL_PURPOSE, THUMBNAIL_TYPE, open_bounded

WIDTH = 480


def thumbnail_of(original: StoredFile) -> StoredFile | None:
    """원본의 작은 판. 열 수 없는 그림이면 None."""
    made = (
        StoredFile.objects.filter(
            purpose=THUMBNAIL_PURPOSE.name, related=original.pk, status=StoredFile.Status.READY
        )
        .order_by("pk")
        .first()
    )
    if made is not None:
        return made
    data = _shrink(original)
    if data is None:
        return None
    return storage.put_bytes(
        None,
        THUMBNAIL_PURPOSE.name,
        name=f"{original.pk}.jpg",
        data=data,
        content_type=THUMBNAIL_TYPE,
        related=original.pk,
    )


def _shrink(original: StoredFile) -> bytes | None:
    buffer = io.BytesIO()
    try:
        with open_bounded(storage.read_bytes(original), original.content_type) as image:
            # 투명한 곳은 흰 바탕이 된다.
            layer = image.convert("RGBA")
            flat = Image.new("RGB", layer.size, "white")
            flat.paste(layer, mask=layer)
            flat.thumbnail((WIDTH, flat.height))
            flat.save(buffer, "JPEG", quality=80)
    except Image.DecompressionBombError, Image.DecompressionBombWarning, OSError, ValueError:
        return None
    except SyntaxError:  # Pillow 가 깨진 PNG 에 던진다
        return None
    return buffer.getvalue()
