"""배포 점검: 운영 설정은 환경 변수만으로 `kit_check --deploy` 를 지나야 한다."""

import re
import runpy
from typing import Any

import pytest
from django.conf import settings
from django.test import override_settings
from sandcorp_kit.core import deploy

_SETTINGS = settings.BASE_DIR / "config" / "settings.py"
_ENV = {
    "DJANGO_SECRET_KEY": "test-only-" + "abcdefghij" * 5,
    "DJANGO_ALLOWED_HOSTS": "vault.example.test",
    "KIT_ENCRYPTION_KEY": "test-only-key-encryption-key",
    "SECURE_HSTS_SECONDS": "3600",
    "BACKUP_STATUS_FILE": "/var/lib/example/backup.json",
    "BACKUP_DESTINATION": "s3://example-bucket/backup",
}
_CHECKED = (
    "DEBUG",
    "SECRET_KEY",
    "ALLOWED_HOSTS",
    "SESSION_COOKIE_SECURE",
    "CSRF_COOKIE_SECURE",
    "SECURE_PROXY_SSL_HEADER",
    "SECURE_HSTS_SECONDS",
    "SANDCORP_KIT",
)


def _findings(monkeypatch: pytest.MonkeyPatch, env: dict[str, str]) -> list[str]:
    for name in _ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.delenv("DJANGO_DEBUG", raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    production: dict[str, Any] = runpy.run_path(str(_SETTINGS))
    values = {name: production[name] for name in _CHECKED if name in production}
    with override_settings(**values):
        return [found.name for found in deploy.findings()]


def test_production_settings_pass_kit_deploy_check(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _findings(monkeypatch, _ENV) == []
    without_backup = {k: v for k, v in _ENV.items() if not k.startswith("BACKUP_")}
    assert _findings(monkeypatch, without_backup) == ["backup"]


def test_every_setting_key_is_listed_in_env_example() -> None:
    read = set(re.findall(r'env\.(?:text|flag|items)\("([A-Z0-9_]+)"', _SETTINGS.read_text()))
    listed = (settings.BASE_DIR / ".env.example").read_text()
    keys = dict(line.split("=", 1) for line in listed.splitlines() if re.match(r"[A-Z]", line))
    assert read <= set(keys)
    assert set(keys.values()) == {""}  # 키 이름만 둔다


@pytest.mark.parametrize("path", ["Jenkinsfile", "docs/operations.md"])
def test_deploy_checks_after_migrate(path: str) -> None:
    text = (settings.BASE_DIR / path).read_text()
    assert text.index("manage.py migrate --noinput") < text.index("manage.py kit_check --deploy")
