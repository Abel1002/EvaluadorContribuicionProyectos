"""Fachada determinista de ingesta de un repositorio (ISSUE-02)."""

from __future__ import annotations

import os
from pathlib import Path

from repo_contrib.bot_detector import BotDetector
from repo_contrib.git_local import (
    DEFAULT_TIMEOUT_SECONDS,
    GitLocalIngestor,
    parse_github_url,
)
from repo_contrib.github_api import GitHubClient
from repo_contrib.ingest_models import (
    EventSource,
    IngestedEvent,
    RepoIngestResult,
)

DEFAULT_CONFIG_PATH = (
    Path(__file__).resolve().parents[2] / "config" / "categories_and_bots.yaml"
)


def ingest_repository(
    repo_url: str,
    *,
    cache_root: Path | str = Path("cache"),
    token: str | None = None,
    config_path: Path | str | None = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    max_commits: int | None = None,
    include_github: bool = True,
    detector: BotDetector | None = None,
    ingestor: GitLocalIngestor | None = None,
    github_client: GitHubClient | None = None,
) -> RepoIngestResult:
    """Ingiere un repositorio combinando Git local y GitHub API opcional.

    Los errores de Git se propagan (sin repositorio local no hay análisis);
    los errores de GitHub se degradan a warnings manteniendo los datos locales.
    """
    repo_slug = parse_github_url(repo_url)
    active_detector = detector or BotDetector.from_yaml(
        config_path or DEFAULT_CONFIG_PATH
    )
    local_ingestor = ingestor or GitLocalIngestor(
        repo_url, cache_root, timeout=timeout
    )
    repo_path = local_ingestor.ensure_repo()
    local_events = active_detector.annotate_all(
        local_ingestor.extract_events(max_commits=max_commits)
    )

    warnings = list(getattr(local_ingestor, "warnings", []))
    events: list[IngestedEvent] = list(local_events)
    github_available = True

    if include_github:
        resolved_token = token if token else os.environ.get("GITHUB_TOKEN")
        owns_client = github_client is None
        client = github_client or GitHubClient(repo_slug, token=resolved_token)
        try:
            outcome = client.fetch_safe()
        finally:
            if owns_client:
                client.close()

        events.extend(outcome.pull_requests)
        local_commit_ids = {
            event.identifier
            for event in local_events
            if event.source == EventSource.COMMIT
        }
        seen_push_ids: set[str] = set()
        for push_event in outcome.push_events:
            if (
                push_event.identifier in local_commit_ids
                or push_event.identifier in seen_push_ids
            ):
                continue
            seen_push_ids.add(push_event.identifier)
            events.append(push_event)

        events = active_detector.annotate_all(events)
        github_available = outcome.available
        warnings.extend(outcome.warnings)

    events.sort(
        key=lambda event: (event.timestamp, event.source.value, event.identifier)
    )
    return RepoIngestResult(
        repo_slug=repo_slug,
        repo_path=str(repo_path),
        events=events,
        github_available=github_available,
        warnings=warnings,
    )
