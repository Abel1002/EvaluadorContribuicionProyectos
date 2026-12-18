"""Cliente de la GitHub REST API con httpx, reintentos y degradación (ISSUE-02)."""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from typing import Any

import httpx

from repo_contrib.git_local import is_binary_path, is_excluded_path
from repo_contrib.ingest_models import (
    AuthorIdentity,
    ChangeType,
    EventSource,
    FileChange,
    GitHubFetchResult,
    IngestedEvent,
    to_utc_iso,
)

GITHUB_API_BASE = "https://api.github.com"
GITHUB_API_VERSION = "2022-11-28"
DEFAULT_TIMEOUT_SECONDS = 10.0
DEFAULT_MAX_RETRIES = 3
DEFAULT_BACKOFF_SECONDS = 1.0
MAX_RETRY_AFTER_SECONDS = 60.0

_SLUG_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_FILE_STATUS_MAP = {
    "added": ChangeType.ADD,
    "removed": ChangeType.DELETE,
    "modified": ChangeType.MODIFY,
    "changed": ChangeType.MODIFY,
    "renamed": ChangeType.MODIFY,
}


class GitHubAPIError(RuntimeError):
    """Error tipado de la GitHub API (incluye degradación controlada)."""


class GitHubRateLimitError(GitHubAPIError):
    """Rate-limit de GitHub agotado tras los reintentos permitidos."""

    def __init__(self, message: str, retry_after_seconds: float | None = None) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


class GitHubClient:
    """Cliente síncrono de GitHub API con timeout, reintentos y backoff."""

    def __init__(
        self,
        repo_slug: str,
        token: str | None = None,
        *,
        base_url: str = GITHUB_API_BASE,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        max_retries: int = DEFAULT_MAX_RETRIES,
        backoff_seconds: float = DEFAULT_BACKOFF_SECONDS,
        max_pages: int = 5,
        per_page: int = 100,
        client: httpx.Client | None = None,
        sleep: Callable[[float], None] | None = None,
    ) -> None:
        if not _SLUG_RE.match(repo_slug):
            raise ValueError(f"repo_slug inválido para GitHub: {repo_slug!r}")
        self.repo_slug = repo_slug
        self._token = token.strip() if token and token.strip() else None
        self._base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.max_retries = max(int(max_retries), 0)
        self.backoff_seconds = float(backoff_seconds)
        self.max_pages = max(int(max_pages), 1)
        self.per_page = max(int(per_page), 1)
        self._sleep = sleep or time.sleep
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": GITHUB_API_VERSION,
        }
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        self._headers = headers
        self._owns_client = client is None
        self._client = client or httpx.Client(timeout=timeout)

    def close(self) -> None:
        """Cierra el cliente HTTP solo si fue creado por esta instancia."""
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> GitHubClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _redact(self, message: str) -> str:
        if self._token:
            return message.replace(self._token, "***")
        return message

    @staticmethod
    def _parse_retry_after(response: httpx.Response) -> float | None:
        raw = response.headers.get("Retry-After")
        if raw is None:
            return None
        try:
            seconds = float(raw.strip())
        except ValueError:
            return None
        if seconds < 0:
            return None
        return min(seconds, MAX_RETRY_AFTER_SECONDS)

    def _request(
        self, path: str, params: dict[str, Any] | None = None
    ) -> httpx.Response:
        url = f"{self._base_url}{path}"
        last_error: Exception | None = None
        last_delay: float | None = None
        for attempt in range(self.max_retries + 1):
            try:
                response = self._client.get(url, params=params, headers=self._headers)
            except httpx.HTTPError as exc:
                last_error = exc
                if attempt < self.max_retries:
                    self._sleep(self.backoff_seconds * (2**attempt))
                    continue
                detail = self._redact(str(exc))
                raise GitHubAPIError(
                    f"tiempo de espera agotado o error de conexión con GitHub API: {detail}"
                ) from exc

            status = response.status_code
            if 200 <= status < 300:
                return response

            is_rate_limited = status == 429 or (
                status == 403
                and response.headers.get("X-RateLimit-Remaining") == "0"
            )
            if is_rate_limited:
                retry_after = self._parse_retry_after(response)
                delay = (
                    retry_after
                    if retry_after is not None
                    else self.backoff_seconds * (2**attempt)
                )
                if attempt < self.max_retries:
                    self._sleep(delay)
                    last_delay = delay
                    continue
                raise GitHubRateLimitError(
                    self._redact(
                        "GitHub ha limitado temporalmente las peticiones desde esta sesión"
                    ),
                    retry_after_seconds=(
                        retry_after if retry_after is not None else last_delay
                    ),
                )

            if 500 <= status < 600:
                if attempt < self.max_retries:
                    self._sleep(self.backoff_seconds * (2**attempt))
                    continue
                raise GitHubAPIError(
                    self._redact(
                        f"GitHub API respondió {status} tras {attempt + 1} intentos"
                    )
                )

            if status == 401:
                raise GitHubAPIError("token inválido o expirado")
            if status == 404:
                raise GitHubAPIError(
                    "repositorio no encontrado o privado sin token"
                )
            raise GitHubAPIError(self._redact(f"GitHub API respondió {status}"))

        detail = self._redact(str(last_error)) if last_error else "sin detalle"
        raise GitHubAPIError(f"GitHub API no respondió: {detail}")

    def _get_paginated(
        self, path: str, params: dict[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        base_params = dict(params or {})
        for page in range(1, self.max_pages + 1):
            page_params = {**base_params, "per_page": self.per_page, "page": page}
            response = self._request(path, params=page_params)
            try:
                data = response.json()
            except ValueError as exc:
                raise GitHubAPIError("Respuesta JSON inválida de GitHub API") from exc
            if not isinstance(data, list):
                raise GitHubAPIError("Respuesta inesperada de GitHub API")
            page_items = [item for item in data if isinstance(item, dict)]
            items.extend(page_items)
            if len(data) < self.per_page:
                break
        return items

    def _fetch_pr_files(self, number: int) -> list[FileChange]:
        raw_files = self._get_paginated(
            f"/repos/{self.repo_slug}/pulls/{number}/files"
        )
        files: list[FileChange] = []
        seen: set[str] = set()
        for raw in raw_files:
            filename = str(raw.get("filename") or "").strip()
            if not filename or filename in seen:
                continue
            seen.add(filename)
            if is_excluded_path(filename) or is_binary_path(filename):
                continue
            try:
                additions = max(int(raw.get("additions") or 0), 0)
            except (TypeError, ValueError):
                additions = 0
            try:
                deletions = max(int(raw.get("deletions") or 0), 0)
            except (TypeError, ValueError):
                deletions = 0
            status = str(raw.get("status") or "").strip().lower()
            files.append(
                FileChange(
                    path=filename,
                    change_type=_FILE_STATUS_MAP.get(status, ChangeType.MODIFY),
                    added_lines=additions,
                    removed_lines=deletions,
                )
            )
        return files

    def fetch_pull_requests(self) -> list[IngestedEvent]:
        """Obtiene todos los PRs (paginado) con sus autores y archivos tocados."""
        raw_pulls = self._get_paginated(
            f"/repos/{self.repo_slug}/pulls", params={"state": "all"}
        )
        events: list[IngestedEvent] = []
        for pr in raw_pulls:
            number = pr.get("number")
            if not isinstance(number, int) or number < 1:
                continue
            head = pr.get("head") or {}
            identifier = pr.get("merge_commit_sha") or head.get("sha")
            if not identifier:
                continue
            raw_timestamp = (
                pr.get("merged_at") or pr.get("updated_at") or pr.get("created_at")
            )
            if not raw_timestamp:
                continue
            user = pr.get("user") or {}
            login = str(user.get("login") or "unknown")
            title = str(pr.get("title") or f"PR #{number}")
            merged_raw = pr.get("merged_at")
            merged_at = to_utc_iso(str(merged_raw)) if merged_raw else None
            files = self._fetch_pr_files(number)
            events.append(
                IngestedEvent(
                    source=EventSource.PULL_REQUEST,
                    identifier=str(identifier),
                    author=AuthorIdentity(name=login, username=login),
                    timestamp=to_utc_iso(str(raw_timestamp)),
                    message=title,
                    files=files,
                    number=number,
                    merged_at=merged_at,
                    counts_towards_totals=False,
                )
            )
        return events

    def fetch_push_events(self) -> list[IngestedEvent]:
        """Obtiene eventos ``PushEvent`` recientes del repositorio."""
        raw_events = self._get_paginated(f"/repos/{self.repo_slug}/events")
        events: list[IngestedEvent] = []
        for raw in raw_events:
            if raw.get("type") != "PushEvent":
                continue
            payload = raw.get("payload") or {}
            head = payload.get("head")
            if not head:
                continue
            created_at = raw.get("created_at")
            if not created_at:
                continue
            actor = raw.get("actor") or {}
            login = str(
                actor.get("login") or actor.get("display_login") or "unknown"
            )
            ref = str(payload.get("ref") or "ref")
            events.append(
                IngestedEvent(
                    source=EventSource.PUSH,
                    identifier=str(head),
                    author=AuthorIdentity(name=login, username=login),
                    timestamp=to_utc_iso(str(created_at)),
                    message=f"push a {ref}",
                    files=[],
                    counts_towards_totals=False,
                )
            )
        return events

    def fetch_safe(self) -> GitHubFetchResult:
        """Devuelve PRs y pushes o degrada con warnings; nunca lanza."""
        try:
            pull_requests = self.fetch_pull_requests()
            push_events = self.fetch_push_events()
            return GitHubFetchResult(
                pull_requests=pull_requests,
                push_events=push_events,
                available=True,
            )
        except (GitHubAPIError, httpx.HTTPError, ValueError, TypeError, KeyError) as exc:
            detail = self._redact(str(exc))
            return GitHubFetchResult(
                available=False,
                warnings=[
                    f"GitHub API no disponible: {detail}. "
                    "Se continúa con datos locales."
                ],
            )
