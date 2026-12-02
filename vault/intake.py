"""웹 입력: 트랙을 정해 요청을 만들고 알린다."""

from dataclasses import dataclass

from sandcorp_kit.core.errors import Conflict, NotFound

from vault.github import Repository, parse_repository, skill_folders
from vault.inputs import InputRefused, check_input_url
from vault.models import DesignRequest
from vault.requests import DuplicateRequest, create_request
from vault.sources import source_key
from vault.webhook import ResendRefused, notify


class RetryRefused(Conflict):
    code = "retry_refused"


@dataclass(frozen=True)
class Choice:
    """스킬이 여럿이라 골라야 한다."""

    url: str
    folders: list[str]


def submit_url(url: str, *, requested_by: str) -> Choice | None:
    check_input_url(url)  # 저장소를 읽기 전에 거른다
    if not source_key(url).startswith("github:"):
        _queue([(url, "url")], requested_by)
        return None
    repository = _repository(url)
    folders = skill_folders(repository)
    if len(folders) > 1:
        return Choice(url, folders)
    if folders:
        _queue([(repository.folder_url(folders[0]), "skill")], requested_by)
    else:
        _queue([(url, "repo")], requested_by)
    return None


def submit_skills(url: str, folders: list[str] | None, *, requested_by: str) -> None:
    """고른 폴더(None 이면 전부)마다 요청 하나. 폴더는 서버가 다시 찾은 것만 받는다."""
    check_input_url(url)
    repository = _repository(url)
    found = skill_folders(repository)
    chosen = found if folders is None else folders
    if not chosen or not set(chosen) <= set(found):
        raise InputRefused("스킬을 골라 주세요.", fields={"folder": ["choice"]})
    _queue([(repository.folder_url(folder), "skill") for folder in chosen], requested_by)


def retry(request_id: int, *, requested_by: str) -> None:
    """실패한 요청의 원천으로 새 요청."""
    failed = DesignRequest.objects.filter(pk=request_id).first()
    if failed is None:
        raise NotFound("요청이 없습니다.")
    if failed.status != DesignRequest.Status.FAILED:
        raise RetryRefused("실패한 요청만 다시 요청할 수 있습니다.")
    _queue([(failed.source, failed.source_type)], requested_by)


def _repository(url: str) -> Repository:
    key = source_key(url)
    repository = parse_repository(url) if key.startswith("github:") else None
    if repository is None:
        raise InputRefused("GitHub 저장소 주소가 아닙니다.", fields={"url": ["repository"]})
    return repository


def _queue(sources: list[tuple[str, str]], requested_by: str) -> None:
    """이미 처리 중인 원천은 건너뛴다(모두면 거부). 알리기에 실패하면 나머지는 알리지 않는다.

    앞 알림에 깬 봇이 먼저 집은 요청은 알릴 것이 없으니 넘어간다."""
    made: list[DesignRequest] = []
    duplicate: DuplicateRequest | None = None
    for url, source_type in sources:
        try:
            made.append(create_request(url, source_type=source_type, requested_by=requested_by))
        except DuplicateRequest as error:
            duplicate = error
    if duplicate is not None and not made:
        raise duplicate
    for request in made:
        try:
            sent = notify(request.pk)
        except ResendRefused, NotFound:
            continue
        if not sent:
            break
