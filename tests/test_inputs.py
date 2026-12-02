import pytest
from sandcorp_kit.auth.testing import FAKE_PUBLIC_IP

from vault.inputs import InputRefused, check_input_url


@pytest.mark.parametrize(
    "url",
    [
        "http://public.example.test/",
        "ftp://public.example.test/",
        "javascript:alert(1)",
        "file:///etc/passwd",
        "",
        "public.example.test",
        "https://user@public.example.test/",
        "https://public.example.test:8443/",
        "https://public.example.test/a b",
        "https://public.example.test/\n",
        "https://localhost/",
        "https://127.0.0.1/",
        "https://127.8.9.1/",
        "https://10.1.2.3/",
        "https://172.16.0.1/",
        "https://172.31.255.254/",
        "https://192.168.1.1/",
        "https://169.254.169.254/",
        "https://0.0.0.0/",
        "https://100.64.0.1/",
        "https://[::1]/",
        "https://[fc00::1]/",
        "https://[fd00::1]/",
        "https://[fe80::1]/",
        "https://[::ffff:127.0.0.1]/",
        f"https://[::ffff:{FAKE_PUBLIC_IP}]/",
        "https://127.1/",
        "https://2130706433/",
        "https://0x7f.0.0.1/",
        "https://private.example.test/",
        "https://linklocal.example.test/",
        "https://mixed.example.test/",
        "https://mapped.example.test/",
        "https://ula.example.test/",
        "https://missing.example.test/",
        "https://public.example.test/" + "a" * 2000,
        "https://public.example.test/\ud800",
    ],
)
def test_refused(url: str) -> None:
    with pytest.raises(InputRefused):
        check_input_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "https://public.example.test",
        "https://www.public.example.test:443/pricing?x=1#top",
        f"https://{FAKE_PUBLIC_IP}/",
        "https://github.com/example/site",
    ],
)
def test_accepted(url: str) -> None:
    assert check_input_url(url).scheme == "https"
