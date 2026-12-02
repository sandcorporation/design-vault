"""바깥 주소 입력 검사. 웹·MCP 의 모든 입구가 `check_input_url` 하나를 거친다."""

import ipaddress

from sandcorp_kit.core.errors import Rejected
from sandcorp_kit.core.outbound import OutboundFailed, OutboundRefused, check, parse

from vault.outbound import current_network

MAX_URL_BYTES = 1500
_RESOLVE_SECONDS = 3.0


class InputRefused(Rejected):
    code = "input_refused"


def check_input_url(url: str, *, field: str = "url") -> None:
    """https·443·공인 주소만 통과시킨다. 해석된 주소가 하나라도 사설이면 거부한다."""
    unreadable = any(char.isspace() or not char.isprintable() or char == "\\" for char in url)
    if not url or unreadable or len(url.encode()) > MAX_URL_BYTES:
        raise _refused(field, "url", "주소를 읽을 수 없습니다.")
    try:
        parsed = parse(url)
        if parsed.scheme != "https" or parsed.port != 443:
            raise _refused(field, "scheme", "https 주소만 받습니다.")
        if parsed.literal is None:
            check(_resolve(parsed.host, parsed.port))
        else:
            check([str(parsed.literal)])
            _refuse_mapped(parsed.host)
    except OutboundRefused as refused:
        if refused.reason == "private_address":
            raise _refused(field, "private_address", "공인 주소만 받습니다.") from refused
        raise _refused(field, "url", "주소를 읽을 수 없습니다.") from refused
    except OutboundFailed as failed:
        raise _refused(field, "resolve", "주소를 찾을 수 없습니다.") from failed


def _resolve(host: str, port: int) -> list[str]:
    network = current_network()
    answers = network.resolve(host, port, network.monotonic() + _RESOLVE_SECONDS)
    for answer in answers:
        _refuse_mapped(answer)
    return answers


def _refuse_mapped(address: str) -> None:
    """IPv4 매핑 IPv6 는 안의 주소가 공인이어도 받지 않는다."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        raise OutboundRefused("private_address")


def _refused(field: str, code: str, message: str) -> InputRefused:
    return InputRefused(message, fields={field: [code]})
