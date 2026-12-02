"""디자인 저장·제출. slug·version·`design_md`·`skill_md` 는 여기서만 만든다."""

import hashlib
from typing import cast

from django.db import connection, transaction

from vault.claims import fenced, finish
from vault.design_schema import DesignData, DesignRejected, validate_design
from vault.models import Design, DesignRequest
from vault.render import design_md, skill_md
from vault.screenshots import attach_screenshots
from vault.sources import site, slug_base, source_key


def submit_design(claim_id: str, payload: object) -> Design:
    """claim 을 확인하고 검증·저장·스크린샷 연결·ready 를 한 트랜잭션으로 한다."""
    with fenced(claim_id) as request:
        design = store_design(request, payload)
        # store_design 의 규격 검사를 지났으므로 모양이 정해져 있다.
        attach_screenshots(request, design, cast(DesignData, payload)["screenshots"])
        finish(request, "submit")
    return design


def store_design(request: DesignRequest, payload: object) -> Design:
    design = validate_design(payload)
    _check_source(request, design["source"])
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


def _check_source(request: DesignRequest, source: DesignData) -> None:
    """제출한 원천은 요청한 그것이어야 하고, 본 페이지는 같은 도메인·저장소여야 한다."""
    errors: dict[str, list[str]] = {}
    if source["type"] != request.source_type:
        errors["source.type"] = ["mismatch"]
    if source_key(source["value"]) != request.source_key:
        errors["source.value"] = ["mismatch"]
    for index, page in enumerate(source["pages"]):
        if site(source_key(page)) != site(request.source_key):
            errors[f"source.pages.{index}"] = ["mismatch"]
    if errors:
        raise DesignRejected("원천이 요청과 다릅니다.", fields=errors)


def _next_version(key: str, base: str) -> tuple[str, int]:
    latest = Design.objects.filter(request__source_key=key).order_by("-version").first()
    if latest is not None:
        return latest.slug, latest.version + 1
    if not Design.objects.filter(slug=base).exists():
        return base, 1
    # 다른 원천이 같은 이름을 이미 쓴다
    return f"{base[:39].rstrip('-')}-{hashlib.sha256(key.encode()).hexdigest()[:8]}", 1
