"""시험 공통.

- 시험 본문(call)의 CPU 시간 한도: `TEST_CPU_LIMIT`(초, 기본 1.0, 0 이면 끔). CI 는 1.5.
  junit 속성 `cpu_seconds` 를 남긴다. 넘으면 한도를 올리지 말고 원인을 줄인다.
- 시험은 바깥 네트워크에 나가지 않는다.
"""

import os
import resource
import time
from collections.abc import Generator

import pytest
from pytest_django import DjangoDbBlocker

_CPU_LIMIT_SECONDS = float(os.environ.get("TEST_CPU_LIMIT", "1.0"))
_spent_key = pytest.StashKey[float]()
_security_writes_seen = 0


def _cpu_seconds() -> float:
    children = resource.getrusage(resource.RUSAGE_CHILDREN)
    return time.process_time() + children.ru_utime + children.ru_stime


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item: pytest.Item) -> Generator[None]:
    started = _cpu_seconds()
    try:
        return (yield)
    finally:
        item.stash[_spent_key] = _cpu_seconds() - started


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(
    item: pytest.Item, call: pytest.CallInfo[None]
) -> Generator[None, pytest.TestReport, pytest.TestReport]:
    report = yield
    spent = item.stash.get(_spent_key, None)
    if report.when == "call" and spent is not None:
        item.user_properties.append(("cpu_seconds", round(spent, 3)))
        report.user_properties.append(("cpu_seconds", round(spent, 3)))
        if _CPU_LIMIT_SECONDS > 0 and spent > _CPU_LIMIT_SECONDS and report.passed:
            report.outcome = "failed"
            report.longrepr = (
                f"시험 본문이 CPU {spent:.2f}초를 썼다 — 한도 {_CPU_LIMIT_SECONDS:g}초"
                " (TEST_CPU_LIMIT). 원인을 찾아 줄인다; 한도를 늘리지 않는다."
            )
    return report


@pytest.fixture(scope="session", autouse=True)
def _preload_urlconf() -> None:
    """첫 요청의 URLconf·스키마 구성 비용을 어느 시험도 혼자 내지 않게 미리 치른다."""
    from django.urls import get_resolver

    _ = get_resolver().url_patterns


def _no_outside(host: str, port: int) -> list[str]:
    raise OSError(f"시험은 바깥에 나가지 않는다: {host}:{port}")


@pytest.fixture(scope="session", autouse=True)
def _offline() -> Generator[None]:
    import functools

    from sandcorp_kit.core.outbound import transport
    from sandcorp_kit.core.outbound.wire import Network

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(transport, "Network", functools.partial(Network, resolver=_no_outside))
        yield


@pytest.fixture(autouse=True)
def _isolated_kit() -> Generator[None]:
    """시험마다 키트 등록부·어댑터(메모리 저장소 포함)를 새로 만든다."""
    from sandcorp_kit.core.ext.testing import isolated

    with isolated():
        yield


@pytest.fixture(autouse=True)
def _forget_security_log(django_db_blocker: DjangoDbBlocker) -> None:
    """보안 기록은 별도 연결로 커밋돼 롤백 뒤에도 남는다 — 앞 시험의 것을 지운다."""
    global _security_writes_seen
    from sandcorp_kit.audit.security import separate_writes
    from sandcorp_kit.audit.testing import forget_committed_security_log

    if separate_writes() == _security_writes_seen:
        return
    with django_db_blocker.unblock():
        forget_committed_security_log()
    _security_writes_seen = separate_writes()
