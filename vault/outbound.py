"""앱이 바깥으로 나가는 전송기의 네트워크. 시험은 `use_network` 로 가짜를 끼운다."""

from collections.abc import Iterable
from contextlib import AbstractContextManager

from sandcorp_kit.core.outbound import Limits, Network, Transmitter, configured
from sandcorp_kit.core.override import Override

_network: Override[Network] = Override()


def use_network(value: Network) -> AbstractContextManager[Network]:
    return _network.use(value)


def transmitter(name: str, *, origins: Iterable[str], limits: Limits) -> Transmitter:
    return configured(name, origins=origins, limits=limits, network=_network.current())
