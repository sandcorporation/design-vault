"""디자인 봇의 MCP 도구. 쓰기는 서비스 함수만 부른다."""

import functools
from collections.abc import Callable
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sandcorp_kit.audit.security import refuse
from sandcorp_kit.core.clock import now
from sandcorp_kit.core.errors import KitError, NotFound
from sandcorp_kit.mcp.registry import ToolContext, tool

from vault import claims
from vault.catalog import find_design, latest_designs
from vault.designs import submit_design
from vault.models import Design, DesignRequest
from vault.screenshots import begin_screenshot, complete_screenshot

_READ = "design.read"
_WRITE = "design.write"
_MAX_LISTED = 100


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ListRequests(Args):
    status: Literal["queued", "running", "ready", "failed", "claimable"] | None = Field(
        default=None, description="claimable 은 지금 집을 수 있는 것(queued + claim 만료 running)"
    )


class RequestId(Args):
    id: int = Field(ge=1, le=2**62)


class ListDesigns(Args):
    query: str = Field(default="", max_length=100)
    track: Literal["A", "B"] | None = None


class GetDesign(Args):
    slug: str = Field(max_length=64)
    version: int | None = Field(default=None, ge=1, le=2**31 - 1)


class Claim(Args):
    claim_id: str = Field(max_length=36)


class UploadScreenshot(Claim):
    # 값의 허용 범위는 서비스 함수만 검사한다. 길이 상한은 감사 행을 위한 것이다.
    kind: str = Field(max_length=16, description="original 또는 example")
    viewport: str = Field(max_length=16, description="desktop 또는 mobile")
    page: int = Field(default=0, description="source.pages 의 순번 0~3")
    content_type: str = Field(max_length=32, description="image/png 또는 image/jpeg")
    size: int = Field(description="바이트 수. 5MB 이하")
    sha256: str = Field(max_length=64, description="올릴 파일의 SHA-256(16진 64자)")


class CompleteScreenshot(Claim):
    id: int = Field(ge=1, le=2**62)


class SubmitDesign(Claim):
    design: dict[str, object]


class FailRequest(Claim):
    reason: str = Field(min_length=1, max_length=500, pattern=r"^[^\x00]*$")


type Handler[A] = Callable[[ToolContext, A], object]


def _write[A: BaseModel](name: str, args: type[A]) -> Callable[[Handler[A]], Handler[A]]:
    """쓰기 도구 등록. 거부는 보안 기록에 남긴다."""

    def register(handler: Handler[A]) -> Handler[A]:
        @functools.wraps(handler)
        def run(context: ToolContext, values: A) -> object:
            try:
                return handler(context, values)
            except KitError as error:
                raise refuse(error, name, error.code) from error

        return tool(name=name, scope=_WRITE, args=args)(run)

    return register


def _request_row(request: DesignRequest) -> dict[str, object]:
    # claim_id 는 claim 한 호출의 응답에만 싣는다.
    return {
        "id": request.pk,
        "status": request.status,
        "track": request.track,
        "source_type": request.source_type,
        "source": request.source,
        "error": request.error,
        "created_at": request.created_at.isoformat(),
        "claim_expires_at": _time(request),
    }


def _time(request: DesignRequest) -> str | None:
    return None if request.claim_expires_at is None else request.claim_expires_at.isoformat()


def _design_row(design: Design) -> dict[str, object]:
    return {
        "slug": design.slug,
        "version": design.version,
        "name": design.name,
        "summary": design.summary,
        "theme": design.theme,
        "track": design.request.track,
    }


@tool(name="list_requests", scope=_READ, args=ListRequests, read_only=True)
def list_requests(context: ToolContext, args: ListRequests) -> object:
    """디자인 요청 목록(오래된 것부터)."""
    found = DesignRequest.objects.order_by("created_at", "pk")
    if args.status == "claimable":
        found = found.filter(claims.claimable(now()))
    elif args.status:
        found = found.filter(status=args.status)
    return {"requests": [_request_row(request) for request in found[:_MAX_LISTED]]}


@tool(name="get_request", scope=_READ, args=RequestId, read_only=True)
def get_request(context: ToolContext, args: RequestId) -> object:
    """디자인 요청 하나."""
    request = DesignRequest.objects.filter(pk=args.id).first()
    if request is None:
        raise NotFound("요청이 없습니다.")
    return _request_row(request)


@tool(name="list_designs", scope=_READ, args=ListDesigns, read_only=True)
def list_designs(context: ToolContext, args: ListDesigns) -> object:
    """저장된 디자인(slug 마다 가장 새 판). 이름·요약 검색, 트랙 거르기."""
    found = latest_designs(args.query, args.track or "")
    return {"designs": [_design_row(design) for design in found[:_MAX_LISTED]]}


@tool(name="get_design", scope=_READ, args=GetDesign, read_only=True)
def get_design(context: ToolContext, args: GetDesign) -> object:
    """디자인 한 판의 전체(DESIGN.md·SKILL.md 포함)."""
    design, versions = find_design(args.slug, args.version)
    return {
        **_design_row(design),
        "versions": versions,
        "source": design.source,
        "tokens": design.tokens,
        "layering": design.layering,
        "rules": design.rules,
        "fits": design.fits,
        "prompt_line": design.prompt_line,
        "example_html": design.example_html,
        "design_md": design.design_md,
        "skill_md": design.skill_md,
    }


@_write("claim_request", RequestId)
def _claim_request(context: ToolContext, args: RequestId) -> object:
    """요청을 15분 동안 집는다. 이후 쓰기에는 돌려받은 claim_id 를 쓴다."""
    request = claims.claim_request(args.id)
    return {"claim_id": request.claim_id, "request": _request_row(request)}


@_write("extend_claim", Claim)
def _extend_claim(context: ToolContext, args: Claim) -> object:
    """claim 을 15분 늘린다(처음 집은 때부터 60분까지)."""
    return {"claim_expires_at": _time(claims.extend_claim(args.claim_id))}


@_write("upload_screenshot", UploadScreenshot)
def _upload_screenshot(context: ToolContext, args: UploadScreenshot) -> object:
    """스크린샷을 올릴 서명 PUT 주소를 받는다. page 는 source.pages 의 순번(0부터)."""
    shot, upload = begin_screenshot(
        context.principal,
        args.claim_id,
        kind=args.kind,
        viewport=args.viewport,
        page=args.page,
        content_type=args.content_type,
        size=args.size,
        sha256=args.sha256,
    )
    return {
        "id": shot.pk,
        "upload": {"url": upload.url, "method": upload.method, "headers": upload.headers},
    }


@_write("complete_screenshot", CompleteScreenshot)
def _complete_screenshot(context: ToolContext, args: CompleteScreenshot) -> object:
    """PUT 을 마친 스크린샷을 검사한다."""
    shot = complete_screenshot(context.principal, args.claim_id, args.id)
    return {"id": shot.pk, "status": shot.status, "width": shot.width, "height": shot.height}


@_write("submit_design", SubmitDesign)
def _submit_design(context: ToolContext, args: SubmitDesign) -> object:
    """디자인을 제출해 요청을 ready 로 만든다. design 은 spec/design.schema.json 을 따른다."""
    design = submit_design(args.claim_id, args.design)
    return {"slug": design.slug, "version": design.version}


@_write("fail_request", FailRequest)
def _fail_request(context: ToolContext, args: FailRequest) -> object:
    """만들 수 없는 요청을 failed 로 닫고 이유를 남긴다."""
    return {"status": claims.fail_request(args.claim_id, args.reason).status}
