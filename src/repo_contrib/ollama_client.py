"""Compatibilidad ISSUE-04/05: narrativa con Ollama local.

La lógica vive en ``repo_contrib.llm_providers`` (ISSUE-06). Este módulo conserva
``LocalNarrativeGenerator`` y los nombres públicos anteriores para no romper a los
consumidores existentes.
"""

from __future__ import annotations

import httpx

from repo_contrib.config import (
    DEFAULT_LLM_TIMEOUT,
    DEFAULT_OLLAMA_BASE_URL,
    DEFAULT_OLLAMA_MODEL,
)
from repo_contrib.llm_providers import (
    ALLOWED_LOCAL_HOSTS,
    SYSTEM_PROMPT,
    NarrativeGenerator,
    OllamaProvider,
    sanitize_narrative,
)

DEFAULT_OLLAMA_TIMEOUT = DEFAULT_LLM_TIMEOUT

__all__ = [
    "ALLOWED_LOCAL_HOSTS",
    "DEFAULT_OLLAMA_BASE_URL",
    "DEFAULT_OLLAMA_MODEL",
    "DEFAULT_OLLAMA_TIMEOUT",
    "SYSTEM_PROMPT",
    "LocalNarrativeGenerator",
    "sanitize_narrative",
]


class LocalNarrativeGenerator(NarrativeGenerator):
    """Generador de narrativa que usa exclusivamente Ollama local."""

    def __init__(
        self,
        *,
        base_url: str = DEFAULT_OLLAMA_BASE_URL,
        model: str = DEFAULT_OLLAMA_MODEL,
        timeout: float = DEFAULT_OLLAMA_TIMEOUT,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        super().__init__(
            OllamaProvider(
                base_url=base_url,
                model=model,
                timeout=timeout,
                transport=transport,
            )
        )

    @property
    def base_url(self) -> str:
        return self.provider.base_url

    @property
    def model(self) -> str:
        return self.provider.model

    @property
    def timeout(self) -> float:
        return self.provider.timeout
