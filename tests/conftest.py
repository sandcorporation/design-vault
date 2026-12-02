from collections.abc import Generator
from typing import NoReturn

import pytest
from django.conf import settings
from sandcorp_kit.auth import outbound
from sandcorp_kit.auth.jwks import clear_jwks_caches
from sandcorp_kit.auth.testing import FakeIssuer
from sandcorp_kit.core.clock import FixedClock, use_clock
from sandcorp_kit.core.outbound import Network, OutboundFailed
from sandcorp_kit.storage.fake import STORE

from tests import fakes
from tests.bot import Bot
from vault import outbound as app_outbound


@pytest.fixture(autouse=True)
def _empty_storage() -> None:
    STORE.clear()


def _no_connect(request: object) -> NoReturn:
    raise OutboundFailed("connect", "none", "refused")


@pytest.fixture(autouse=True)
def _fake_network() -> Generator[None]:
    """앱이 바깥을 보는 이음매 하나(입력 검사의 해석, 웹훅·GitHub 전송)를 가짜로 바꾼다."""
    network = Network(resolver=fakes.resolve, connector=_no_connect)
    with app_outbound.use_network(network):
        yield


@pytest.fixture
def clock() -> Generator[FixedClock]:
    fixed = FixedClock()
    with use_clock(fixed):
        yield fixed


@pytest.fixture
def idp() -> Generator[FakeIssuer]:
    issuer = FakeIssuer(
        settings.TEST_ISSUER,
        f"{settings.TEST_ISSUER}/.well-known/jwks.json",
        audience=settings.MCP_RESOURCE_URL,
    )
    clear_jwks_caches()  # 시험마다 서명 키가 새로 생긴다
    with outbound.use_network(issuer.network):
        yield issuer


@pytest.fixture
def bot(idp: FakeIssuer, clock: FixedClock) -> Bot:
    return Bot(idp)
