"""시험용 빠른 해시(MD5)가 운영 설정에 새지 않는다."""

from config import settings


def test_production_password_hasher_is_pbkdf2() -> None:
    hashers = getattr(settings, "PASSWORD_HASHERS", None)
    assert hashers is None or hashers[0] == "django.contrib.auth.hashers.PBKDF2PasswordHasher"
