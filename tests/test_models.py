import threading

import pytest
from django.db import IntegrityError, connection, transaction

from tests.designs import valid_design
from vault.designs import store_design
from vault.inputs import InputRefused
from vault.models import Design, DesignRequest
from vault.requests import DuplicateRequest, create_request

pytestmark = pytest.mark.django_db


def _request(url: str = "https://public.example.test/", source_type: str = "url") -> DesignRequest:
    return create_request(url, source_type=source_type)


def test_request_fields() -> None:
    made = _request("https://www.Public.example.test/?a=1")
    assert (made.track, made.status, made.source_key) == ("A", "queued", "public.example.test")
    assert made.source == "https://www.Public.example.test/?a=1"
    skill = _request("https://github.com/example/skills", "skill")
    assert (skill.track, skill.source_key) == ("B", "github:example/skills")


@pytest.mark.parametrize(
    ("url", "source_type"),
    [
        ("http://public.example.test/", "url"),
        ("https://private.example.test/", "url"),
        ("https://public.example.test/", "repo"),
        ("https://public.example.test/", "skill"),
    ],
)
def test_create_request_checks_input(url: str, source_type: str) -> None:
    with pytest.raises(InputRefused):
        create_request(url, source_type=source_type)
    assert not DesignRequest.objects.exists()


def test_one_active_request_per_source() -> None:
    first = _request()
    with pytest.raises(DuplicateRequest):
        _request("https://www.public.example.test")
    DesignRequest.objects.filter(pk=first.pk).update(status="running")
    with pytest.raises(DuplicateRequest):
        _request()
    DesignRequest.objects.filter(pk=first.pk).update(status="failed")
    _request()


def test_database_refuses_second_active_row() -> None:
    first = _request()
    with pytest.raises(IntegrityError), transaction.atomic():
        DesignRequest.objects.create(
            track="A", source_type="url", source=first.source, source_key=first.source_key
        )


@pytest.mark.django_db(transaction=True)
def test_concurrent_inputs_make_one_request() -> None:
    barrier = threading.Barrier(2)
    outcomes: list[str] = []

    def submit() -> None:
        try:
            barrier.wait(timeout=5)
            _request()
            outcomes.append("made")
        except DuplicateRequest:
            outcomes.append("duplicate")
        finally:
            connection.close()

    threads = [threading.Thread(target=submit) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert sorted(outcomes) == ["duplicate", "made"]
    assert DesignRequest.objects.count() == 1


def _store(url: str) -> Design:
    design = valid_design()
    design["source"] = {"type": "url", "value": url, "pages": [url]}
    return store_design(_request(url), design)


def test_claim_id_has_partial_index() -> None:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT indexdef FROM pg_indexes WHERE indexname = %s", ["vault_request_claim_id"]
        )
        (definition,) = cursor.fetchone()
    assert "(claim_id)" in definition
    assert "WHERE" in definition


def test_versions_count_up_per_source() -> None:
    first_request = _request()
    first = store_design(first_request, valid_design())
    DesignRequest.objects.filter(pk=first_request.pk).update(status="ready")
    second = store_design(_request(), valid_design())
    assert (first.slug, first.version) == ("public-example-test", 1)
    assert (second.slug, second.version) == ("public-example-test", 2)
    assert first.skill_md.startswith("---\nname: public-example-test-design\n")
    assert first.design_md.startswith("# ")


def test_slugs_of_different_sources_never_collide() -> None:
    first = _store("https://public.example.test/a-b")
    second = _store("https://public.example.test/a/b")
    assert first.slug == "public-example-test-a-b"
    assert second.slug != first.slug
    assert second.slug.startswith("public-example-test-a-b-")
    assert second.version == 1
    assert Design.objects.count() == 2
