"""Detector determinista de autores bot/IA para eventos de ingesta (ISSUE-02)."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from repo_contrib.config import ConfigLoader
from repo_contrib.ingest_models import AuthorIdentity, IngestedEvent


class BotDetector:
    """Clasifica autores como bot/IA usando exclusivamente el YAML del proyecto.

    Solo se evalúa el autor primario. Los trailers ``Co-Authored-By`` nunca
    convierten un evento humano en bot ni participan en el reparto de líneas.
    """

    def __init__(self, config: ConfigLoader) -> None:
        self.config = config

    @classmethod
    def from_yaml(cls, path: Path | str) -> BotDetector:
        """Carga los patrones de bots desde un archivo YAML validado."""
        return cls(ConfigLoader.load_from_yaml(path))

    def is_ai_bot(self, author: AuthorIdentity) -> bool:
        """True si algún candidato del autor primario coincide con un patrón activo."""
        candidates: list[str | None] = [author.username, author.name, author.email]
        if author.email and "@" in author.email:
            candidates.append(author.email.split("@", 1)[0])

        for candidate in candidates:
            if candidate and candidate.strip() and self.config.is_bot(candidate.strip()):
                return True
        return False

    def annotate(self, event: IngestedEvent) -> IngestedEvent:
        """Devuelve una copia del evento con ``is_ai_bot`` recalculado."""
        return event.model_copy(update={"is_ai_bot": self.is_ai_bot(event.author)})

    def annotate_all(self, events: Sequence[IngestedEvent]) -> list[IngestedEvent]:
        """Anota una secuencia completa sin mutar los eventos originales."""
        return [self.annotate(event) for event in events]

    def split(
        self, events: Sequence[IngestedEvent]
    ) -> tuple[list[IngestedEvent], list[IngestedEvent]]:
        """Separa eventos en (humanos, bots) tras anotarlos."""
        annotated = self.annotate_all(events)
        humans = [event for event in annotated if not event.is_ai_bot]
        bots = [event for event in annotated if event.is_ai_bot]
        return humans, bots
