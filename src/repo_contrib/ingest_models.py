"""Modelos internos de ingesta (ISSUE-02) y conversión a contratos ISSUE-01."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from repo_contrib.models import CommitRecord, PullRequestRecord


class ChangeType(str, Enum):
    """Tipo de cambio de un archivo dentro de un evento."""

    ADD = "add"
    MODIFY = "modify"
    DELETE = "delete"


class EventSource(str, Enum):
    """Origen de un evento de contribución."""

    COMMIT = "commit"
    PULL_REQUEST = "pull_request"
    PUSH = "push"


def to_utc_iso(value: str) -> str:
    """Normaliza una fecha ISO-8601 a UTC con offset explícito ``+00:00``.

    Acepta sufijos ``Z``, offsets horarios y fechas sin zona (que se asumen UTC).
    """
    text = value.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).isoformat()


class AuthorIdentity(BaseModel):
    """Autor primario de un evento, tal y como lo entregan Git o GitHub."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    email: str | None = None
    username: str | None = None

    @property
    def match_key(self) -> str:
        """Clave estable para agrupar autores: username → email → name."""
        for candidate in (self.username, self.email, self.name):
            if candidate and candidate.strip():
                return candidate.strip().casefold()
        return self.name.strip().casefold()


class FileChange(BaseModel):
    """Cambio producido en un archivo por un evento."""

    model_config = ConfigDict(extra="forbid")

    path: str = Field(min_length=1)
    change_type: ChangeType
    added_lines: int = Field(default=0, ge=0)
    removed_lines: int = Field(default=0, ge=0)
    is_binary: bool = False

    @field_validator("path")
    @classmethod
    def _strip_path(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("La ruta del archivo no puede estar vacía.")
        return stripped

    @property
    def changed_lines(self) -> int:
        """Total de líneas añadidas y eliminadas del archivo."""
        return self.added_lines + self.removed_lines


class IngestedEvent(BaseModel):
    """Evento de contribución normalizado (commit, pull request o push)."""

    model_config = ConfigDict(extra="forbid")

    source: EventSource
    identifier: str = Field(min_length=1)
    author: AuthorIdentity
    timestamp: str = Field(min_length=1)
    message: str = ""
    files: list[FileChange] = Field(default_factory=list)
    co_authored_by: list[AuthorIdentity] = Field(default_factory=list)
    number: int | None = Field(default=None, ge=1)
    merged_at: str | None = None
    is_ai_bot: bool = False
    counts_towards_totals: bool = True

    @field_validator("files")
    @classmethod
    def _validate_unique_paths(cls, files: list[FileChange]) -> list[FileChange]:
        seen: set[str] = set()
        for file_change in files:
            if file_change.path in seen:
                raise ValueError(f"Ruta duplicada en el evento: {file_change.path}")
            seen.add(file_change.path)
        return files

    @model_validator(mode="after")
    def _validate_source_rules(self) -> IngestedEvent:
        if self.source == EventSource.PULL_REQUEST:
            if self.number is None:
                raise ValueError("Un evento pull_request requiere número de PR.")
            if not self.message.strip():
                raise ValueError("Un evento pull_request requiere título.")
        elif self.number is not None:
            raise ValueError("Solo los eventos pull_request pueden tener número de PR.")
        return self

    @property
    def added_lines(self) -> int:
        return sum(file_change.added_lines for file_change in self.files)

    @property
    def removed_lines(self) -> int:
        return sum(file_change.removed_lines for file_change in self.files)

    @property
    def changed_files(self) -> list[str]:
        """Rutas únicas en orden de aparición."""
        seen: set[str] = set()
        ordered: list[str] = []
        for file_change in self.files:
            if file_change.path not in seen:
                seen.add(file_change.path)
                ordered.append(file_change.path)
        return ordered


class GitHubFetchResult(BaseModel):
    """Resultado de una consulta a la API de GitHub con degradación incluida."""

    model_config = ConfigDict(extra="forbid")

    pull_requests: list[IngestedEvent] = Field(default_factory=list)
    push_events: list[IngestedEvent] = Field(default_factory=list)
    available: bool = True
    warnings: list[str] = Field(default_factory=list)


class RepoIngestResult(BaseModel):
    """Resultado completo y determinista de ingerir un repositorio."""

    model_config = ConfigDict(extra="forbid")

    repo_slug: str = Field(min_length=1)
    repo_path: str = Field(min_length=1)
    events: list[IngestedEvent] = Field(default_factory=list)
    github_available: bool = True
    warnings: list[str] = Field(default_factory=list)

    @property
    def human_events(self) -> list[IngestedEvent]:
        return [event for event in self.events if not event.is_ai_bot]

    @property
    def bot_events(self) -> list[IngestedEvent]:
        return [event for event in self.events if event.is_ai_bot]

    @property
    def authors(self) -> list[AuthorIdentity]:
        """Autores únicos en orden de primera aparición."""
        seen: set[str] = set()
        ordered: list[AuthorIdentity] = []
        for event in self.events:
            key = event.author.match_key
            if key not in seen:
                seen.add(key)
                ordered.append(event.author)
        return ordered

    def to_commit_records(self) -> list[CommitRecord]:
        """Convierte los eventos COMMIT a los contratos públicos de ISSUE-01."""
        return [
            CommitRecord(
                sha=event.identifier,
                timestamp=event.timestamp,
                changed_files=event.changed_files,
            )
            for event in self.events
            if event.source == EventSource.COMMIT
        ]

    def to_pull_request_records(self) -> list[PullRequestRecord]:
        """Convierte los eventos PULL_REQUEST a los contratos de ISSUE-01."""
        return [
            PullRequestRecord(
                sha=event.identifier,
                title=event.message,
                merged_at=event.merged_at,
                changed_files=event.changed_files,
            )
            for event in self.events
            if event.source == EventSource.PULL_REQUEST
        ]
