"""디자인 저장. slug·version·`design_md`·`skill_md` 는 여기서만 만든다."""

import hashlib

from django.db import connection, transaction

from vault.design_schema import validate_design
from vault.models import Design, DesignRequest
from vault.render import design_md, skill_md
from vault.sources import slug_base


def store_design(request: DesignRequest, payload: object) -> Design:
    design = validate_design(payload)
    base = slug_base(request.source_key)
    with transaction.atomic():
        # 같은 slug 를 노리는 저장을 한 줄로 세운다(version 은 잠근 채 +1).
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", [f"vault.slug:{base}"]
            )
        slug, version = _next_version(request.source_key, base)
        return Design.objects.create(
            request=request,
            slug=slug,
            version=version,
            name=design["name"],
            source=design["source"],
            theme=design["theme"],
            summary=design["summary"],
            tokens=design["tokens"],
            layering=design["layering"],
            rules=design["rules"],
            fits=design["fits"],
            prompt_line=design["prompt_line"],
            example_html=design["example_html"],
            design_md=design_md(slug, design),
            skill_md=skill_md(slug, design),
        )


def _next_version(key: str, base: str) -> tuple[str, int]:
    latest = Design.objects.filter(request__source_key=key).order_by("-version").first()
    if latest is not None:
        return latest.slug, latest.version + 1
    if not Design.objects.filter(slug=base).exists():
        return base, 1
    # 다른 원천이 같은 이름을 이미 쓴다
    return f"{base[:39].rstrip('-')}-{hashlib.sha256(key.encode()).hexdigest()[:8]}", 1
