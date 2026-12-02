import pytest
from django.contrib.auth.models import User
from django.contrib.sessions.models import Session
from django.test import Client, override_settings

from tests.factories import user_with_sub

pytestmark = pytest.mark.django_db


def test_anonymous_goes_to_login(client: Client) -> None:
    response = client.get("/")
    assert response.status_code == 302
    assert response["Location"] == "/login?next=/"
    assert client.get("/login").status_code == 200


def test_anonymous_visit_creates_no_session(client: Client) -> None:
    """익명 방문·크롤러가 세션 행을 쌓지 않는다. 세션은 로그인 시작 버튼을 눌러야 생긴다."""
    for path in ("/", "/designs/some-design", "/screenshots/1"):
        assert client.get(path, follow=True).status_code == 200
    assert client.post("/requests", {"url": "https://public.example.test/"}).status_code == 302
    assert Session.objects.count() == 0
    assert not client.cookies


def test_allowed_sub_gets_in(client: Client) -> None:
    client.force_login(user_with_sub("owner-sub"))
    assert client.get("/").status_code == 200


@pytest.mark.parametrize(
    ("sub", "provider"),
    [("other-sub", "sandcorp"), ("owner-sub", "another-provider")],
)
def test_account_outside_allow_list_is_403(client: Client, sub: str, provider: str) -> None:
    client.force_login(user_with_sub(sub, provider=provider))
    assert client.get("/").status_code == 403


def test_account_without_external_identity_is_403(client: Client) -> None:
    client.force_login(User.objects.create(username="owner-sub"))
    assert client.get("/").status_code == 403


def test_empty_allow_list_lets_nobody_in(client: Client) -> None:
    client.force_login(user_with_sub("owner-sub"))
    with override_settings(DESIGN_VAULT_ALLOWED_SUBS=frozenset()):
        assert client.get("/").status_code == 403


def test_no_password_login_entrance(client: Client) -> None:
    user = user_with_sub("owner-sub", username="owner")
    user.set_password("fake-password-for-test")
    user.save()
    form = {"username": "owner", "password": "fake-password-for-test"}
    assert client.post("/login", form).status_code == 405
    assert client.get("/login?username=owner&password=fake-password-for-test").status_code == 200
    assert client.get("/").status_code == 302  # 로그인되지 않았다
    page = client.get("/login").content.decode()
    assert "<input" not in page and "<form" not in page


def test_logout(client: Client) -> None:
    client.force_login(user_with_sub("owner-sub"))
    assert client.post("/logout").status_code == 302
    assert client.get("/").status_code == 302


def test_logout_requires_csrf_token() -> None:
    strict = Client(enforce_csrf_checks=True)
    strict.force_login(user_with_sub("owner-sub"))
    assert strict.post("/logout").status_code == 403
