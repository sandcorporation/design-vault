"""가짜 해석기. 시험은 바깥 DNS 를 쓰지 않는다."""

from sandcorp_kit.auth.testing import FAKE_PUBLIC_IP

_NAMES: dict[str, list[str]] = {
    "localhost": ["127.0.0.1", "::1"],
    "private.example.test": ["10.0.0.5"],
    "linklocal.example.test": ["169.254.10.10"],
    "mixed.example.test": [FAKE_PUBLIC_IP, "192.168.0.7"],
    "mapped.example.test": [f"::ffff:{FAKE_PUBLIC_IP}"],
    "ula.example.test": ["fd12:3456::1"],
}
_PUBLIC_NAMES = ("example.com", "example.test", "github.com", "example.org")


def resolve(host: str, port: int) -> list[str]:
    if host in _NAMES:
        return _NAMES[host]
    if host.startswith("missing."):
        raise OSError("이름이 없다")
    if host.endswith(_PUBLIC_NAMES):
        return [FAKE_PUBLIC_IP]
    raise OSError("이름이 없다")
