import pytest
from django.contrib.auth.models import User
from django.test import Client, override_settings

from tests.factories import user_with_sub

pytestmark = pytest.mark.django_db


def test_anonymous_goes_to_login(client: Client) -> None:
    response = client.get("/")
    assert response.status_code == 302
    assert response["Location"] == "/login?next=/"
    assert client.get("/login").status_code == 200


def test_allowed_sub_gets_in(client: Client) -> None:
    client.force_login(user_with_sub("owner-sub"))
    assert client.get("/").status_code == 200


@pytest.mark.parametrize(
    ("sub", "provider"),
    [("other-sub", "oidc"), ("owner-sub", "another-provider")],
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


def test_password_login_keeps_next_on_this_host(client: Client) -> None:
    user = user_with_sub("owner-sub", username="owner")
    user.set_password("fake-password-for-test")
    user.save()
    form = {"username": "owner", "password": "fake-password-for-test"}
    response = client.post("/login", {**form, "next": "https://evil.example.com/"})
    assert response.status_code == 302
    assert response["Location"] == "/"
    assert client.get("/").status_code == 200
    assert client.post("/logout").status_code == 302
    assert client.get("/").status_code == 302


def test_wrong_password_shows_form_again(client: Client) -> None:
    response = client.post("/login", {"username": "nobody", "password": "wrong"})
    assert response.status_code == 401
    assert 'role="alert"' in response.content.decode()


def test_login_requires_csrf_token() -> None:
    strict = Client(enforce_csrf_checks=True)
    assert strict.post("/login", {"username": "a", "password": "b"}).status_code == 403
