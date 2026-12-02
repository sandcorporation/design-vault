from collections.abc import Generator

import pytest
from django.conf import settings
from sandcorp_kit.auth import outbound
from sandcorp_kit.auth.jwks import clear_jwks_caches
from sandcorp_kit.auth.testing import FakeIssuer
from sandcorp_kit.core.clock import FixedClock, use_clock
from sandcorp_kit.storage.fake import STORE

from tests.bot import Bot


@pytest.fixture(autouse=True)
def _empty_storage() -> None:
    STORE.clear()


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
