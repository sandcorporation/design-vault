"""배포 점검: 운영 설정은 환경 변수만으로 `kit_check --deploy` 를 지나야 한다."""

import os
import re
import runpy
import subprocess
from pathlib import Path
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


@pytest.mark.parametrize("path", ["deploy/deploy.sh", "docs/operations.md"])
def test_deploy_checks_after_migrate(path: str) -> None:
    text = (settings.BASE_DIR / path).read_text()
    assert text.index("manage.py migrate --noinput") < text.index("manage.py kit_check --deploy")


_RUNS = [("", 0, 4), ("migrate", 1, 2), ("up", 2, 4)]


@pytest.mark.parametrize(("failing", "code", "calls"), _RUNS)
def test_deploy_script(tmp_path: Path, failing: str, code: int, calls: int) -> None:
    log = tmp_path / "calls"
    docker = tmp_path / "docker"
    docker.write_text(
        "#!/bin/sh\n"
        'echo "$PWD|${COMPOSE_PROJECT_NAME-unset}|${COMPOSE_FILE-unset}|$*" >>"$CALLS"\n'
        'case " $* " in *" ${FAILING:-none} "*) exit 17 ;; esac\n'
    )
    docker.chmod(0o755)
    env = {
        "PATH": f"{tmp_path}:{os.environ['PATH']}",
        "CALLS": str(log),
        "FAILING": failing,
        "APP_IMAGE": "registry.example.test/app:abc",
        "DEPLOY_DIR": str(tmp_path),
        "COMPOSE_PROJECT_NAME": "from-library",
        "COMPOSE_FILE": "from-library.yml",
    }
    script = settings.BASE_DIR / "deploy" / "deploy.sh"
    assert subprocess.run(["bash", str(script)], env=env, check=False).returncode == code
    lines = log.read_text().splitlines()
    assert len(lines) == calls
    assert all(line.startswith(f"{tmp_path}|unset|unset|compose ") for line in lines)


def _images(name: str, pattern: str) -> list[str]:
    return re.findall(pattern, (settings.BASE_DIR / name).read_text(), flags=re.M)


def test_outside_images_are_pinned_by_digest() -> None:
    dockerfile = _images("Dockerfile", r"^(?:FROM|COPY --from=)\s*(\S*[:/]\S*)")
    compose = _images("compose.yaml", r"^\s*image:\s*(\S+)")
    ci_db = _images("scripts/ci/db.sh", r"^image=(\S+)")
    assert (len(dockerfile), len(compose), len(ci_db)) == (3, 1, 1)
    for image in dockerfile + compose + ci_db:
        assert re.search(r":[\w.-]+@sha256:[0-9a-f]{64}$", image), image
    assert compose == ci_db  # 로컬과 CI 의 DB 가 같다
    buildkit = _images(".github/workflows/release.yml", r"driver-opts: image=(\S+)")
    assert buildkit
    for image in buildkit:
        assert re.search(r":[\w.-]+@sha256:[0-9a-f]{64}$", image), image


def test_template_cache_is_saved_under_the_looked_up_key() -> None:
    """저장 때 키를 다시 계산하면 migrate 의 부산물이 섞여 PR 검사가 캐시를 못 찾는다."""
    workflow = (settings.BASE_DIR / ".github/workflows/release.yml").read_text()
    pattern = r"cache/save@\S+(?: #.*)?\s+with:\s+path: \.ci-cache/pgtpl\.sql\s+key: (.+)"
    saved = re.search(pattern, workflow)
    assert saved and saved[1] == "${{ steps.pgtpl.outputs.cache-primary-key }}"


def test_workflows_pin_actions_and_drop_checkout_credentials() -> None:
    for path in sorted((settings.BASE_DIR / ".github" / "workflows").glob("*.yml")):
        text = path.read_text()
        used = re.findall(r"^\s*(?:- )?uses: (\S+)", text, flags=re.M)
        for ref in used:
            assert ref.startswith("./") or re.search(r"@[0-9a-f]{40}$", ref), f"{path.name}: {ref}"
        checkouts = sum(ref.startswith("actions/checkout@") for ref in used)
        assert text.count("persist-credentials: false") == checkouts, path.name
