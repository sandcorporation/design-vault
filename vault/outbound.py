"""앱이 바깥을 보는 네트워크 하나(전송과 주소 해석). 시험은 `use_network` 로 가짜를 끼운다."""

from collections.abc import Iterable
from contextlib import AbstractContextManager

from sandcorp_kit.core.outbound import Limits, Network, Transmitter, configured
from sandcorp_kit.core.override import Override

_network: Override[Network] = Override()


def use_network(value: Network) -> AbstractContextManager[Network]:
    return _network.use(value)


def current_network() -> Network:
    return _network.current() or Network()


def transmitter(name: str, *, origins: Iterable[str], limits: Limits) -> Transmitter:
    return configured(name, origins=origins, limits=limits, network=_network.current())
