"""Tests del cliente GitHub API con respx (ISSUE-02)."""

from __future__ import annotations

import httpx
import pytest
import respx

from repo_contrib.github_api import (
    GitHubAPIError,
    GitHubClient,
    GitHubRateLimitError,
)
from repo_contrib.ingest_models import ChangeType, EventSource

PULLS_URL = "https://api.github.com/repos/owner/repo/pulls"
EVENTS_URL = "https://api.github.com/repos/owner/repo/events"


def _pr_json(number: int = 7, **overrides: object) -> dict[str, object]:
    data: dict[str, object] = {
        "number": number,
        "title": "Añade login",
        "user": {"login": "ana-dev"},
        "merge_commit_sha": "merge123",
        "head": {"sha": "head123"},
        "merged_at": "2026-03-01T10:00:00Z",
        "updated_at": "2026-03-01T09:00:00Z",
        "created_at": "2026-02-01T09:00:00Z",
        "state": "closed",
    }
    data.update(overrides)
    return data


def _push_json(head: str = "push123", login: str = "ana-dev") -> dict[str, object]:
    return {
        "type": "PushEvent",
        "actor": {"login": login},
        "created_at": "2026-03-02T12:00:00Z",
        "payload": {"head": head, "ref": "refs/heads/main"},
    }


def test_fetch_pull_requests_maps_fields_and_files():
    files_url = "https://api.github.com/repos/owner/repo/pulls/7/files"
    with respx.mock:
        respx.get(PULLS_URL).mock(
            return_value=httpx.Response(200, json=[_pr_json()])
        )
        respx.get(files_url).mock(
            return_value=httpx.Response(
                200,
                json=[
                    {
                        "filename": "src/app.py",
                        "status": "added",
                        "additions": 10,
                        "deletions": 0,
                    }
                ],
            )
        )
        with GitHubClient("owner/repo", sleep=lambda _: None) as client:
            events = client.fetch_pull_requests()

    assert len(events) == 1
    event = events[0]
    assert event.source == EventSource.PULL_REQUEST
    assert event.identifier == "merge123"
    assert event.number == 7
    assert event.message == "Añade login"
    assert event.author.name == "ana-dev"
    assert event.author.username == "ana-dev"
    assert event.timestamp == "2026-03-01T10:00:00+00:00"
    assert event.merged_at == "2026-03-01T10:00:00+00:00"
    assert event.counts_towards_totals is False
    assert [(f.path, f.change_type, f.added_lines, f.removed_lines) for f in event.files] == [
        ("src/app.py", ChangeType.ADD, 10, 0)
    ]


def test_fetch_pull_requests_maps_file_status_to_change_type():
    files_url = "https://api.github.com/repos/owner/repo/pulls/8/files"
    pr = _pr_json(
        number=8,
        merge_commit_sha=None,
        head={"sha": "head8"},
        merged_at=None,
        updated_at="2026-03-05T12:00:00Z",
    )
    files = [
        {"filename": "nuevo.py", "status": "added", "additions": 1, "deletions": 0},
        {"filename": "viejo.py", "status": "removed", "additions": 0, "deletions": 2},
        {"filename": "edit.py", "status": "modified", "additions": 3, "deletions": 1},
        {"filename": "cambiado.py", "status": "changed", "additions": 1, "deletions": 1},
        {"filename": "renombrado.py", "status": "renamed", "additions": 0, "deletions": 0},
        {"filename": "copiado.py", "status": "copied", "additions": 4, "deletions": 0},
    ]
    with respx.mock:
        respx.get(PULLS_URL).mock(return_value=httpx.Response(200, json=[pr]))
        respx.get(files_url).mock(return_value=httpx.Response(200, json=files))
        with GitHubClient("owner/repo", sleep=lambda _: None) as client:
            events = client.fetch_pull_requests()

    event = events[0]
    assert event.identifier == "head8"
    assert event.merged_at is None
    assert event.timestamp == "2026-03-05T12:00:00+00:00"
    assert [f.change_type for f in event.files] == [
        ChangeType.ADD,
        ChangeType.DELETE,
        ChangeType.MODIFY,
        ChangeType.MODIFY,
        ChangeType.MODIFY,
        ChangeType.MODIFY,
    ]


def test_fetch_pull_requests_applies_path_exclusions():
    files_url = "https://api.github.com/repos/owner/repo/pulls/7/files"
    files = [
        {"filename": "package-lock.json", "status": "modified", "additions": 9, "deletions": 2},
        {"filename": "uv.lock", "status": "modified", "additions": 3, "deletions": 1},
        {
            "filename": "frontend/node_modules/x.js",
            "status": "modified",
            "additions": 1,
            "deletions": 1,
        },
        {"filename": ".venv/lib/x.py", "status": "added", "additions": 1, "deletions": 0},
        {"filename": "assets/logo.png", "status": "added", "additions": 0, "deletions": 0},
        {"filename": "src/app.py", "status": "modified", "additions": 5, "deletions": 2},
    ]
    with respx.mock:
        respx.get(PULLS_URL).mock(
            return_value=httpx.Response(200, json=[_pr_json()])
        )
        respx.get(files_url).mock(return_value=httpx.Response(200, json=files))
        with GitHubClient("owner/repo", sleep=lambda _: None) as client:
            events = client.fetch_pull_requests()

    assert [f.path for f in events[0].files] == ["src/app.py"]
    assert events[0].files[0].added_lines == 5
    assert events[0].files[0].removed_lines == 2


def test_fetch_push_events_filters_pushevents():
    payload = [
        _push_json(head="push123"),
        {"type": "IssuesEvent", "actor": {"login": "ana-dev"}},
        {
            "type": "PushEvent",
            "actor": {"login": "ana-dev"},
            "created_at": "2026-03-02T12:00:00Z",
            "payload": {"ref": "refs/heads/main"},
        },
    ]
    with respx.mock:
        respx.get(EVENTS_URL).mock(return_value=httpx.Response(200, json=payload))
        with GitHubClient("owner/repo", sleep=lambda _: None) as client:
            events = client.fetch_push_events()

    assert len(events) == 1
    event = events[0]
    assert event.source == EventSource.PUSH
    assert event.identifier == "push123"
    assert event.author.username == "ana-dev"
    assert event.message == "push a refs/heads/main"
    assert event.timestamp == "2026-03-02T12:00:00+00:00"
    assert event.files == []
    assert event.counts_towards_totals is False


def test_client_sends_authorization_header_only_with_token():
    with respx.mock:
        route = respx.get(EVENTS_URL).mock(return_value=httpx.Response(200, json=[]))
        with GitHubClient("owner/repo", token="secret-token", sleep=lambda _: None) as client:
            client.fetch_push_events()
        with GitHubClient("owner/repo", token=None, sleep=lambda _: None) as client:
            client.fetch_push_events()

    with_token = route.calls[0].request.headers
    without_token = route.calls[1].request.headers
    assert with_token["authorization"] == "Bearer secret-token"
    assert with_token["accept"] == "application/vnd.github+json"
    assert with_token["x-github-api-version"] == "2022-11-28"
    assert "authorization" not in without_token


def test_client_retries_on_429_and_honours_retry_after():
    sleeps: list[float] = []
    with respx.mock:
        route = respx.get(PULLS_URL).mock(
            side_effect=[
                httpx.Response(429, headers={"Retry-After": "2"}, json={"message": "rate"}),
                httpx.Response(200, json=[]),
            ]
        )
        with GitHubClient(
            "owner/repo",
            max_retries=2,
            backoff_seconds=1.0,
            sleep=sleeps.append,
        ) as client:
            assert client.fetch_pull_requests() == []

    assert len(route.calls) == 2
    assert sleeps == [2.0]


def test_client_raises_rate_limit_error_after_max_retries():
    sleeps: list[float] = []
    with respx.mock:
        route = respx.get(PULLS_URL).mock(
            return_value=httpx.Response(429, json={"message": "rate"})
        )
        with GitHubClient(
            "owner/repo",
            max_retries=2,
            backoff_seconds=1.0,
            sleep=sleeps.append,
        ) as client:
            with pytest.raises(GitHubRateLimitError) as exc_info:
                client.fetch_pull_requests()

    assert len(route.calls) == 3
    assert sleeps == [1.0, 2.0]
    assert exc_info.value.retry_after_seconds == 2.0

    sleeps.clear()
    with respx.mock:
        route = respx.get(PULLS_URL).mock(
            return_value=httpx.Response(
                403,
                headers={"X-RateLimit-Remaining": "0"},
                json={"message": "rate limit"},
            )
        )
        with GitHubClient(
            "owner/repo",
            max_retries=0,
            sleep=sleeps.append,
        ) as client:
            with pytest.raises(GitHubRateLimitError):
                client.fetch_pull_requests()
    assert len(route.calls) == 1
    assert sleeps == []


def test_client_retries_on_5xx_then_succeeds():
    sleeps: list[float] = []
    with respx.mock:
        route = respx.get(PULLS_URL).mock(
            side_effect=[
                httpx.Response(500, json={"message": "boom"}),
                httpx.Response(502, json={"message": "bad gateway"}),
                httpx.Response(200, json=[]),
            ]
        )
        with GitHubClient(
            "owner/repo",
            max_retries=3,
            backoff_seconds=0.5,
            sleep=sleeps.append,
        ) as client:
            assert client.fetch_pull_requests() == []

    assert len(route.calls) == 3
    assert sleeps == [0.5, 1.0]


def test_client_raises_api_error_on_404_without_retry():
    sleeps: list[float] = []
    with respx.mock:
        route = respx.get(PULLS_URL).mock(
            return_value=httpx.Response(404, json={"message": "Not Found"})
        )
        with GitHubClient(
            "owner/repo",
            max_retries=3,
            sleep=sleeps.append,
        ) as client:
            with pytest.raises(GitHubAPIError) as exc_info:
                client.fetch_pull_requests()

    assert "repositorio no encontrado o privado sin token" in str(exc_info.value)
    assert len(route.calls) == 1
    assert sleeps == []

    with respx.mock:
        route = respx.get(PULLS_URL).mock(
            return_value=httpx.Response(401, json={"message": "Bad credentials"})
        )
        with GitHubClient(
            "owner/repo",
            token="secret-token",
            max_retries=3,
            sleep=sleeps.append,
        ) as client:
            with pytest.raises(GitHubAPIError) as exc_info:
                client.fetch_pull_requests()
    assert "token inválido o expirado" in str(exc_info.value)
    assert "secret-token" not in str(exc_info.value)
    assert len(route.calls) == 1
    assert sleeps == []


def test_client_raises_api_error_on_timeout_after_retries():
    sleeps: list[float] = []
    with respx.mock:
        route = respx.get(PULLS_URL).mock(side_effect=httpx.ReadTimeout("timeout"))
        with GitHubClient(
            "owner/repo",
            max_retries=2,
            backoff_seconds=0.1,
            sleep=sleeps.append,
        ) as client:
            with pytest.raises(GitHubAPIError) as exc_info:
                client.fetch_pull_requests()

    assert "tiempo de espera agotado" in str(exc_info.value)
    assert len(route.calls) == 3
    assert sleeps == [0.1, 0.2]


def test_fetch_safe_returns_warning_and_no_events_on_error():
    sleeps: list[float] = []
    with respx.mock:
        route = respx.get(PULLS_URL).mock(
            return_value=httpx.Response(500, json={"message": "boom"})
        )
        with GitHubClient(
            "owner/repo",
            token="SUPER_SECRET",
            max_retries=1,
            sleep=sleeps.append,
        ) as client:
            result = client.fetch_safe()

    assert len(route.calls) == 2
    assert result.available is False
    assert result.pull_requests == []
    assert result.push_events == []
    assert len(result.warnings) == 1
    assert "GitHub API no disponible" in result.warnings[0]
    assert "SUPER_SECRET" not in result.warnings[0]

    with respx.mock:
        respx.get(PULLS_URL).mock(return_value=httpx.Response(200, json=[]))
        respx.get(EVENTS_URL).mock(return_value=httpx.Response(200, json=[]))
        with GitHubClient("owner/repo", sleep=lambda _: None) as client:
            ok_result = client.fetch_safe()
    assert ok_result.available is True
    assert ok_result.warnings == []


def test_pagination_stops_on_short_page_and_respects_max_pages():
    with respx.mock:
        route = respx.get(EVENTS_URL).mock(
            side_effect=[
                httpx.Response(200, json=[_push_json("p1a"), _push_json("p1b")]),
                httpx.Response(200, json=[_push_json("p2a"), _push_json("p2b")]),
                httpx.Response(200, json=[_push_json("p3a"), _push_json("p3b")]),
            ]
        )
        with GitHubClient(
            "owner/repo",
            per_page=2,
            max_pages=3,
            sleep=lambda _: None,
        ) as client:
            events = client.fetch_push_events()

    assert len(route.calls) == 3
    assert [call.request.url.params["page"] for call in route.calls] == ["1", "2", "3"]
    assert [event.identifier for event in events] == ["p1a", "p1b", "p2a", "p2b", "p3a", "p3b"]

    with respx.mock:
        route = respx.get(EVENTS_URL).mock(
            side_effect=[
                httpx.Response(200, json=[_push_json("p1a"), _push_json("p1b")]),
                httpx.Response(200, json=[_push_json("p2a")]),
            ]
        )
        with GitHubClient(
            "owner/repo",
            per_page=2,
            max_pages=5,
            sleep=lambda _: None,
        ) as client:
            events = client.fetch_push_events()

    assert len(route.calls) == 2
    assert [event.identifier for event in events] == ["p1a", "p1b", "p2a"]


def test_client_validates_repo_slug():
    with pytest.raises(ValueError):
        GitHubClient("not-a-slug")
    with pytest.raises(ValueError):
        GitHubClient("owner/repo/extra")
