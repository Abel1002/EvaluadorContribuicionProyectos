"""Tests del detector de bots y de la fachada de ingesta (ISSUE-02)."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from repo_contrib.bot_detector import BotDetector
from repo_contrib.ingest import ingest_repository
from repo_contrib.ingest_models import (
    AuthorIdentity,
    ChangeType,
    EventSource,
    FileChange,
    GitHubFetchResult,
    IngestedEvent,
)


class FakeIngestor:
    """Ingestor en memoria para probar la fachada sin Git real."""

    def __init__(self, events: list[IngestedEvent], repo_path: Path) -> None:
        self._events = events
        self._repo_path = repo_path
        self.warnings: list[str] = []

    @property
    def repo_slug(self) -> str:
        return "owner/repo"

    @property
    def repo_path(self) -> Path:
        return self._repo_path

    def ensure_repo(self) -> Path:
        return self._repo_path

    def extract_events(self, *, max_commits: int | None = None) -> list[IngestedEvent]:
        return list(self._events)


class FakeGitHubClient:
    """Cliente GitHub falso que devuelve un resultado prefijado."""

    def __init__(self, outcome: GitHubFetchResult) -> None:
        self._outcome = outcome
        self.safe_calls = 0

    def fetch_safe(self) -> GitHubFetchResult:
        self.safe_calls += 1
        return self._outcome


def _human_event(
    sha: str = "sha1",
    timestamp: str = "2026-01-01T00:00:00+00:00",
    source: EventSource = EventSource.COMMIT,
    **extra: object,
) -> IngestedEvent:
    data: dict[str, object] = {
        "source": source,
        "identifier": sha,
        "author": AuthorIdentity(name="Ana Pérez", email="ana@example.com", username="ana-dev"),
        "timestamp": timestamp,
        "message": f"feat: {sha}",
        "files": [FileChange(path="src/app.py", change_type=ChangeType.ADD, added_lines=2)],
    }
    if source != EventSource.COMMIT:
        data["counts_towards_totals"] = False
    data.update(extra)
    return IngestedEvent(**data)


def test_is_ai_bot_matches_yaml_patterns(config_path: Path):
    detector = BotDetector.from_yaml(config_path)

    bot_authors = [
        AuthorIdentity(name="dependabot[bot]", username="dependabot[bot]"),
        AuthorIdentity(name="Claude", username="claude-3"),
        AuthorIdentity(name="GitHub Copilot", username="copilot-swe-agent[bot]"),
        AuthorIdentity(name="Renovate", email="renovate[bot]@users.noreply.github.com"),
        AuthorIdentity(name="Claude Dev", username=None),
        AuthorIdentity(name="Ana", email="claude-assistant@example.com"),
        AuthorIdentity(name="Bot raro", username="cualquier-cosa[bot]"),
    ]

    assert all(detector.is_ai_bot(author) for author in bot_authors)


def test_is_ai_bot_is_false_for_human_authors(config_path: Path):
    detector = BotDetector.from_yaml(config_path)
    humans = [
        AuthorIdentity(name="Ana Pérez", email="ana@example.com", username="ana-dev"),
        AuthorIdentity(name="María López", email="maria@empresa.es"),
        AuthorIdentity(name="Carlos", username="carlos_99"),
    ]

    assert not any(detector.is_ai_bot(author) for author in humans)


def test_human_commit_with_claude_co_author_stays_human(config_path: Path):
    detector = BotDetector.from_yaml(config_path)
    event = _human_event(
        co_authored_by=[AuthorIdentity(name="Claude", email="noreply@anthropic.com")]
    )

    annotated = detector.annotate(event)

    assert annotated.is_ai_bot is False
    assert annotated.co_authored_by == [
        AuthorIdentity(name="Claude", email="noreply@anthropic.com")
    ]
    assert annotated.author.username == "ana-dev"


def test_bot_detector_loads_real_project_config(config_path: Path, tmp_path: Path):
    detector = BotDetector.from_yaml(config_path)

    assert len(detector.config.categories) == 5
    assert detector.is_ai_bot(AuthorIdentity(name="dependabot[bot]")) is True
    assert detector.is_ai_bot(AuthorIdentity(name="ana-dev", username="ana-dev")) is False

    bad_yaml = tmp_path / "bad.yaml"
    bad_yaml.write_text("categories:\n  - name: desconocida\n", encoding="utf-8")
    with pytest.raises(ValidationError):
        BotDetector.from_yaml(bad_yaml)


def test_annotate_does_not_mutate_input_and_is_idempotent(config_path: Path):
    detector = BotDetector.from_yaml(config_path)
    event = _human_event(
        author=AuthorIdentity(
            name="dependabot[bot]",
            username="dependabot[bot]",
            email="dependabot[bot]@users.noreply.github.com",
        )
    )

    annotated = detector.annotate(event)
    again = detector.annotate(annotated)

    assert annotated.is_ai_bot is True
    assert event.is_ai_bot is False
    assert again.model_dump() == annotated.model_dump()


def test_split_separates_humans_and_bots(config_path: Path):
    detector = BotDetector.from_yaml(config_path)
    human = _human_event(sha="human1")
    bot = _human_event(
        sha="bot1",
        author=AuthorIdentity(name="dependabot[bot]", username="dependabot[bot]"),
    )

    humans, bots = detector.split([human, bot])

    assert [event.identifier for event in humans] == ["human1"]
    assert [event.identifier for event in bots] == ["bot1"]
    assert humans[0].is_ai_bot is False
    assert bots[0].is_ai_bot is True


def test_ingest_repository_degrades_when_github_is_unavailable(
    config_path: Path, tmp_path: Path
):
    local_event = _human_event(sha="local1")
    ingestor = FakeIngestor([local_event], tmp_path)
    client = FakeGitHubClient(
        GitHubFetchResult(
            available=False,
            warnings=["GitHub API no disponible: rate limit. Se continúa con datos locales."],
        )
    )

    result = ingest_repository(
        "https://github.com/owner/repo.git",
        cache_root=tmp_path,
        config_path=config_path,
        detector=BotDetector.from_yaml(config_path),
        ingestor=ingestor,
        github_client=client,
    )

    assert client.safe_calls == 1
    assert result.github_available is False
    assert result.repo_slug == "owner/repo"
    assert result.repo_path == str(tmp_path.resolve())
    assert [event.identifier for event in result.events] == ["local1"]
    assert any("GitHub API no disponible" in warning for warning in result.warnings)


def test_ingest_repository_deduplicates_push_events_by_head_sha(
    config_path: Path, tmp_path: Path
):
    local_commit = _human_event(sha="abc123")
    ingestor = FakeIngestor([local_commit], tmp_path)
    pr = _human_event(
        sha="merge999",
        timestamp="2026-01-03T00:00:00+00:00",
        source=EventSource.PULL_REQUEST,
        number=4,
        message="Añade login",
        merged_at="2026-01-03T00:00:00+00:00",
    )
    duplicate_push = _human_event(
        sha="abc123",
        timestamp="2026-01-04T00:00:00+00:00",
        source=EventSource.PUSH,
        message="push a refs/heads/main",
    )
    other_push = _human_event(
        sha="zzz999",
        timestamp="2026-01-05T00:00:00+00:00",
        source=EventSource.PUSH,
        message="push a refs/heads/dev",
    )
    client = FakeGitHubClient(
        GitHubFetchResult(
            pull_requests=[pr],
            push_events=[duplicate_push, other_push],
            available=True,
        )
    )

    result = ingest_repository(
        "https://github.com/owner/repo.git",
        cache_root=tmp_path,
        config_path=config_path,
        detector=BotDetector.from_yaml(config_path),
        ingestor=ingestor,
        github_client=client,
    )

    ids = [event.identifier for event in result.events]
    assert "abc123" in ids
    assert "merge999" in ids
    assert "zzz999" in ids
    assert len([event for event in result.events if event.identifier == "abc123"]) == 1
    assert len(result.events) == 3
    assert result.github_available is True


def test_ingest_repository_orders_events_deterministically(
    config_path: Path, tmp_path: Path
):
    same_time = "2026-01-01T00:00:00+00:00"
    push = _human_event(
        sha="push000",
        timestamp="2025-12-31T00:00:00+00:00",
        source=EventSource.PUSH,
        message="push a refs/heads/main",
    )
    pr = _human_event(
        sha="pr000",
        timestamp=same_time,
        source=EventSource.PULL_REQUEST,
        number=1,
        message="PR",
        merged_at=same_time,
    )
    commit = _human_event(sha="commit0", timestamp=same_time)
    ingestor = FakeIngestor([commit], tmp_path)
    client = FakeGitHubClient(
        GitHubFetchResult(pull_requests=[pr], push_events=[push], available=True)
    )

    result = ingest_repository(
        "https://github.com/owner/repo.git",
        cache_root=tmp_path,
        config_path=config_path,
        detector=BotDetector.from_yaml(config_path),
        ingestor=ingestor,
        github_client=client,
    )

    assert [(event.timestamp, event.source.value, event.identifier) for event in result.events] == [
        ("2025-12-31T00:00:00+00:00", "push", "push000"),
        (same_time, "commit", "commit0"),
        (same_time, "pull_request", "pr000"),
    ]
    assert result.events == sorted(
        result.events, key=lambda e: (e.timestamp, e.source.value, e.identifier)
    )
