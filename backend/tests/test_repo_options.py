"""Catalog of `.gitignore` templates and licenses (RF-02, D5): anonymous reads, 24h cache and fallback."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from datetime import timedelta

import httpx
import pytest
import respx

from app.models.mixins import utcnow
from app.services import repo_options

API = "https://api.github.com"

GITIGNORE = ["Node", "Python", "Rust"]
LICENSES = [
    {"key": "mit", "name": "MIT License", "spdx_id": "MIT", "url": f"{API}/licenses/mit"},
    {"key": "apache-2.0", "name": "Apache License 2.0", "spdx_id": "Apache-2.0", "url": f"{API}/licenses/apache-2.0"},
]


@pytest.fixture(autouse=True)
def clear_catalog_cache() -> Iterator[None]:
    repo_options.clear_cache()
    yield
    repo_options.clear_cache()


@pytest.fixture
def github() -> Iterator[respx.MockRouter]:
    with respx.mock(assert_all_called=False) as router:
        yield router


def catalog(router: respx.MockRouter) -> tuple[respx.Route, respx.Route]:
    return (
        router.get(f"{API}/gitignore/templates").mock(return_value=httpx.Response(200, json=GITIGNORE)),
        router.get(f"{API}/licenses").mock(return_value=httpx.Response(200, json=LICENSES)),
    )


def test_catalog_is_read_anonymously_from_github(github: respx.MockRouter) -> None:
    templates, licenses = catalog(github)

    options = asyncio.run(repo_options.get_repo_options())

    assert options.source == "github"
    assert options.gitignore_templates == GITIGNORE
    assert [(item.key, item.name, item.spdx_id) for item in options.licenses] == [
        ("mit", "MIT License", "MIT"),
        ("apache-2.0", "Apache License 2.0", "Apache-2.0"),
    ]
    for route in (templates, licenses):
        assert "authorization" not in route.calls.last.request.headers


def test_successful_catalog_is_cached_for_24_hours(
    github: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    templates, licenses = catalog(github)
    start = utcnow()
    monkeypatch.setattr(repo_options, "utcnow", lambda: start)

    first = asyncio.run(repo_options.get_repo_options())
    assert first.source == "github"
    assert templates.calls.call_count == 1 and licenses.calls.call_count == 1

    # Within 24h the cache answers without touching GitHub.
    monkeypatch.setattr(repo_options, "utcnow", lambda: start + timedelta(hours=23, minutes=59))
    second = asyncio.run(repo_options.get_repo_options())
    assert second.fetched_at == first.fetched_at
    assert templates.calls.call_count == 1 and licenses.calls.call_count == 1

    # After 24h the catalog is read again.
    monkeypatch.setattr(repo_options, "utcnow", lambda: start + timedelta(hours=24, minutes=1))
    third = asyncio.run(repo_options.get_repo_options())
    assert third.fetched_at == start + timedelta(hours=24, minutes=1)
    assert templates.calls.call_count == 2 and licenses.calls.call_count == 2


@pytest.mark.parametrize(
    "failure",
    [
        httpx.Response(500, json={"message": "Server Error"}),
        httpx.Response(
            403,
            headers={"x-ratelimit-remaining": "0", "x-ratelimit-reset": "0"},
            json={"message": "API rate limit exceeded"},
        ),
        httpx.Response(200, json={"unexpected": "body"}),
    ],
)
def test_catalog_falls_back_when_github_fails(
    github: respx.MockRouter, failure: httpx.Response
) -> None:
    github.get(f"{API}/gitignore/templates").mock(return_value=failure)
    github.get(f"{API}/licenses").mock(return_value=httpx.Response(200, json=LICENSES))

    options = asyncio.run(repo_options.get_repo_options())

    assert options.source == "fallback"
    assert options.gitignore_templates == list(repo_options.FALLBACK_GITIGNORE_TEMPLATES)
    assert [item.key for item in options.licenses] == [item.key for item in repo_options.FALLBACK_LICENSES]


def test_fallback_is_retried_after_a_short_window(github: respx.MockRouter, monkeypatch: pytest.MonkeyPatch) -> None:
    templates, licenses = catalog(github)
    templates.mock(return_value=httpx.Response(500, json={"message": "Server Error"}))
    start = utcnow()
    monkeypatch.setattr(repo_options, "utcnow", lambda: start)

    assert asyncio.run(repo_options.get_repo_options()).source == "fallback"
    assert templates.calls.call_count == 1

    # The fallback itself is cached for a few minutes, not for the whole 24h window.
    assert asyncio.run(repo_options.get_repo_options()).source == "fallback"
    assert templates.calls.call_count == 1
    monkeypatch.setattr(repo_options, "utcnow", lambda: start + repo_options.FALLBACK_TTL)
    assert asyncio.run(repo_options.get_repo_options()).source == "fallback"
    assert templates.calls.call_count == 2
    assert licenses.calls.call_count == 0  # a failing .gitignore read never reached /licenses
