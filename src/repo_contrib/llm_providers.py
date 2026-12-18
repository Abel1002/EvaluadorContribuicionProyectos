"""Proveedores LLM intercambiables y flujo común de narrativa (ISSUE-06).

Proveedores:
- ``ollama`` (por defecto, local): ``POST {base}/api/chat``.
- ``claude-cli``: ``claude -p --model <modelo>`` vía ``subprocess`` (sin ``shell``).
- ``anthropic``: API HTTP con ``ANTHROPIC_API_KEY`` del entorno.

Los tres pasan por ``NarrativeGenerator``: scrub del prompt antes de enviarlo,
sanitizador determinista después de recibir la respuesta y texto de respaldo ante
cualquier fallo. Los porcentajes nunca salen de Python.
"""

from __future__ import annotations

import os
import re
import subprocess
from collections.abc import Sequence
from typing import Protocol, runtime_checkable
from urllib.parse import urlparse

import httpx

from repo_contrib.config import (
    DEFAULT_ANTHROPIC_MODEL,
    DEFAULT_CLAUDE_MODEL,
    DEFAULT_LLM_TIMEOUT,
    DEFAULT_OLLAMA_BASE_URL,
    DEFAULT_OLLAMA_MODEL,
    LLMConfig,
    LLMProviderName,
)
from repo_contrib.models import PersonNarrative

ALLOWED_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
CLAUDE_CLI_COMMAND = "claude"
ANTHROPIC_API_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_API_VERSION = "2023-06-01"
ANTHROPIC_API_KEY_ENV = "ANTHROPIC_API_KEY"
ANTHROPIC_MAX_TOKENS = 512

SYSTEM_PROMPT = (
    "Eres un analista técnico que redacta en español. "
    "Describe de forma cualitativa y breve la contribución de la persona usando "
    "únicamente su nombre asignado. No menciones usernames, correos electrónicos "
    "ni alias crudos. No calcules ni menciones porcentajes: los porcentajes ya "
    "fueron calculados en Python y no deben aparecer en tu texto. "
    "Basa tu respuesta solo en el contexto proporcionado."
)

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_PERCENT_RE = re.compile(r"\d+(?:[.,]\d+)?\s*%")
_PERCENT_WORDS_RE = re.compile(r"\s+por\s+ciento\b", re.IGNORECASE)
_SPACE_RE = re.compile(r"\s+")
_SPACE_BEFORE_PUNCTUATION_RE = re.compile(r"\s+([.,;:])")
_PREAMBLE_LINE_RE = re.compile(
    r"^(?:¡?\s*(?:claro|por supuesto|entendido|aquí (?:tienes|está)|a continuación)\b.*)$",
    re.IGNORECASE,
)
_PLACEHOLDER = "\x00ASSIGNED_NAME\x00"


class LLMProviderError(RuntimeError):
    """Fallo de un proveedor. El mensaje nunca incluye el prompt ni su respuesta."""


@runtime_checkable
class LLMProvider(Protocol):
    """Interfaz común de los proveedores LLM."""

    name: str
    model: str
    timeout: float

    def complete(self, system_prompt: str, user_content: str) -> str:
        """Devuelve el texto generado o lanza ``LLMProviderError``."""
        ...


def _validated_model(model: str) -> str:
    normalized = (model or "").strip()
    if not normalized:
        raise ValueError("El nombre del modelo no puede estar vacío.")
    return normalized


def _validated_timeout(timeout: float) -> float:
    if timeout <= 0:
        raise ValueError("El timeout debe ser positivo.")
    return float(timeout)


def _fallback_summary(assigned_name: str) -> str:
    return (
        f"{assigned_name} ha contribuido al proyecto con cambios técnicos "
        "distribuidos en las áreas identificadas por el análisis determinista."
    )


def _mask_assigned_name(text: str, assigned_name: str) -> str:
    pattern = re.compile(re.escape(assigned_name), re.IGNORECASE)
    return pattern.sub(lambda _match: _PLACEHOLDER, text)


def _remove_forbidden_tokens(text: str, forbidden_tokens: Sequence[str]) -> str:
    tokens = sorted(
        {token.strip() for token in forbidden_tokens if token and token.strip()},
        key=len,
        reverse=True,
    )
    result = text
    for token in tokens:
        pattern = re.compile(
            rf"(?<!\w)@?{re.escape(token)}(?!\w)",
            re.IGNORECASE,
        )
        result = pattern.sub("", result)
    return result


def _strip_percentages(text: str) -> str:
    result = _PERCENT_RE.sub("", text)
    result = _PERCENT_WORDS_RE.sub("", result)
    return result.replace("%", "")


def _scrub_input(
    text: str,
    assigned_name: str,
    forbidden_tokens: Sequence[str],
) -> str:
    if not text:
        return ""
    masked = _mask_assigned_name(text, assigned_name)
    scrubbed = _EMAIL_RE.sub("", masked)
    scrubbed = _remove_forbidden_tokens(scrubbed, forbidden_tokens)
    scrubbed = _strip_percentages(scrubbed)
    scrubbed = _SPACE_RE.sub(" ", scrubbed).strip()
    return scrubbed.replace(_PLACEHOLDER, assigned_name)


def sanitize_narrative(
    text: str,
    *,
    assigned_name: str,
    forbidden_tokens: Sequence[str] = (),
) -> str:
    """Limpia la salida del LLM para que use solo el nombre asignado y sea segura.

    Es el único sanitizador post-LLM; los tres proveedores lo usan.
    """
    safe_name = assigned_name.strip()
    if not safe_name:
        raise ValueError("El nombre asignado no puede estar vacío.")

    masked = _mask_assigned_name(text or "", safe_name)
    cleaned = _EMAIL_RE.sub("", masked)
    cleaned = _remove_forbidden_tokens(cleaned, forbidden_tokens)
    cleaned = _strip_percentages(cleaned)

    lines = [line.strip() for line in cleaned.splitlines() if line.strip()]
    lines = [line for line in lines if not _PREAMBLE_LINE_RE.match(line)]
    cleaned = " ".join(lines)
    cleaned = _SPACE_RE.sub(" ", cleaned).strip()
    cleaned = _SPACE_BEFORE_PUNCTUATION_RE.sub(r"\1", cleaned)
    cleaned = cleaned.replace(_PLACEHOLDER, safe_name).strip()

    if not cleaned.strip(" .,;:-"):
        return _fallback_summary(safe_name)
    if safe_name.casefold() not in cleaned.casefold():
        return f"{safe_name}: {cleaned}"
    return cleaned


class OllamaProvider:
    """Ollama local vía ``/api/chat`` sin streaming. Solo acepta hosts locales."""

    name = "ollama"

    def __init__(
        self,
        *,
        base_url: str = DEFAULT_OLLAMA_BASE_URL,
        model: str = DEFAULT_OLLAMA_MODEL,
        timeout: float = DEFAULT_LLM_TIMEOUT,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        normalized_url = (base_url or "").strip().rstrip("/")
        parsed = urlparse(normalized_url)
        host = (parsed.hostname or "").lower()
        if parsed.scheme not in {"http", "https"} or host not in ALLOWED_LOCAL_HOSTS:
            raise ValueError(
                "Ollama debe apuntar a un host local (localhost, 127.0.0.1 o ::1)."
            )
        self.base_url = normalized_url
        self.model = _validated_model(model)
        self.timeout = _validated_timeout(timeout)
        self._client = httpx.Client(timeout=self.timeout, transport=transport)

    def close(self) -> None:
        self._client.close()

    def complete(self, system_prompt: str, user_content: str) -> str:
        payload = {
            "model": self.model,
            "stream": False,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ],
        }
        try:
            response = self._client.post(f"{self.base_url}/api/chat", json=payload)
        except httpx.HTTPError as exc:
            raise LLMProviderError("Ollama no respondió a tiempo o no está disponible.") from exc
        if not 200 <= response.status_code < 300:
            raise LLMProviderError(f"Ollama devolvió HTTP {response.status_code}.")
        try:
            data = response.json()
        except ValueError as exc:
            raise LLMProviderError("La respuesta de Ollama no es JSON válido.") from exc
        message = data.get("message") if isinstance(data, dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        return content if isinstance(content, str) else ""


class ClaudeCliProvider:
    """``claude -p --model <modelo>`` con el prompt por stdin (suscripción local)."""

    name = "claude-cli"

    def __init__(
        self,
        *,
        model: str = DEFAULT_CLAUDE_MODEL,
        timeout: float = DEFAULT_LLM_TIMEOUT,
    ) -> None:
        self.model = _validated_model(model)
        self.timeout = _validated_timeout(timeout)

    def complete(self, system_prompt: str, user_content: str) -> str:
        prompt = f"{system_prompt}\n\n{user_content}"
        try:
            completed = subprocess.run(
                [CLAUDE_CLI_COMMAND, "-p", "--model", self.model],
                input=prompt,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=self.timeout,
            )
        except FileNotFoundError as exc:
            raise LLMProviderError(
                "claude no está instalado o no está en el PATH."
            ) from exc
        except subprocess.TimeoutExpired as exc:
            raise LLMProviderError(
                f"claude superó el timeout de {self.timeout:g} s."
            ) from exc
        except OSError as exc:
            raise LLMProviderError("No se pudo ejecutar claude.") from exc
        if completed.returncode != 0:
            raise LLMProviderError(
                f"claude terminó con código {completed.returncode}."
            )
        return completed.stdout or ""


class AnthropicApiProvider:
    """API de Anthropic (Messages). Requiere ``ANTHROPIC_API_KEY``; sin clave no hay red."""

    name = "anthropic"

    def __init__(
        self,
        *,
        model: str = DEFAULT_ANTHROPIC_MODEL,
        timeout: float = DEFAULT_LLM_TIMEOUT,
        api_key_env: str = ANTHROPIC_API_KEY_ENV,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.model = _validated_model(model)
        self.timeout = _validated_timeout(timeout)
        self._api_key_env = api_key_env
        self._client = httpx.Client(timeout=self.timeout, transport=transport)

    def close(self) -> None:
        self._client.close()

    def complete(self, system_prompt: str, user_content: str) -> str:
        api_key = (os.environ.get(self._api_key_env) or "").strip()
        if not api_key:
            raise LLMProviderError(
                f"Falta la variable de entorno {self._api_key_env}."
            )
        headers = {
            "x-api-key": api_key,
            "anthropic-version": ANTHROPIC_API_VERSION,
            "content-type": "application/json",
        }
        payload = {
            "model": self.model,
            "max_tokens": ANTHROPIC_MAX_TOKENS,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_content}],
        }
        try:
            response = self._client.post(ANTHROPIC_API_URL, headers=headers, json=payload)
        except httpx.HTTPError as exc:
            raise LLMProviderError("La API de Anthropic no respondió a tiempo.") from exc
        if not 200 <= response.status_code < 300:
            raise LLMProviderError(
                f"La API de Anthropic devolvió HTTP {response.status_code}."
            )
        try:
            data = response.json()
        except ValueError as exc:
            raise LLMProviderError("La respuesta de Anthropic no es JSON válido.") from exc
        blocks = data.get("content") if isinstance(data, dict) else None
        if not isinstance(blocks, list):
            return ""
        texts = [
            block["text"]
            for block in blocks
            if isinstance(block, dict)
            and block.get("type") == "text"
            and isinstance(block.get("text"), str)
        ]
        return " ".join(texts)


class NarrativeGenerator:
    """Flujo común: scrub → proveedor → sanitizador, con respaldo determinista."""

    def __init__(self, provider: LLMProvider) -> None:
        self.provider = provider
        self.warnings: list[str] = []

    def close(self) -> None:
        close = getattr(self.provider, "close", None)
        if callable(close):
            close()

    def __enter__(self) -> NarrativeGenerator:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def generate_narrative(
        self,
        assigned_name: str,
        context: str = "",
        *,
        forbidden_tokens: Sequence[str] = (),
    ) -> PersonNarrative:
        """Genera la narrativa de una persona o devuelve el respaldo determinista."""
        safe_name = assigned_name.strip()
        if not safe_name:
            raise ValueError("El nombre asignado no puede estar vacío.")

        tokens = [token for token in forbidden_tokens if token and token.strip()]
        safe_context = _scrub_input(context, safe_name, tokens)
        user_content = f"Nombre asignado: {safe_name}"
        if safe_context:
            user_content = f"{user_content}\n{safe_context}"

        try:
            raw = self.provider.complete(SYSTEM_PROMPT, user_content)
        except (LLMProviderError, httpx.HTTPError) as exc:
            self.warnings.append(f"{safe_name}: narrativa de respaldo ({exc})")
            return PersonNarrative(
                assigned_name=safe_name,
                contributions_summary=_fallback_summary(safe_name),
            )

        summary = sanitize_narrative(
            raw,
            assigned_name=safe_name,
            forbidden_tokens=tokens,
        )
        return PersonNarrative(
            assigned_name=safe_name,
            contributions_summary=summary,
        )


def build_narrative_generator(
    llm: LLMConfig,
    *,
    provider: LLMProviderName | None = None,
    model: str | None = None,
    ollama_url: str | None = None,
    timeout: float | None = None,
    transport: httpx.BaseTransport | None = None,
) -> NarrativeGenerator:
    """Crea el generador según precedencia CLI > YAML > ``ollama``.

    El modelo explícito gana; si no, se usa el del proveedor resuelto
    (``model``, ``claude_model`` o ``anthropic_model`` de ``llm``).
    """
    selected = LLMProviderName(provider) if provider is not None else llm.provider
    effective_timeout = float(timeout) if timeout is not None else llm.timeout_seconds
    explicit_model = (model or "").strip() or None

    built: LLMProvider
    if selected is LLMProviderName.OLLAMA:
        built = OllamaProvider(
            base_url=ollama_url or llm.ollama_url,
            model=explicit_model or llm.model,
            timeout=effective_timeout,
            transport=transport,
        )
    elif selected is LLMProviderName.CLAUDE_CLI:
        built = ClaudeCliProvider(
            model=explicit_model or llm.claude_model,
            timeout=effective_timeout,
        )
    else:
        built = AnthropicApiProvider(
            model=explicit_model or llm.anthropic_model,
            timeout=effective_timeout,
            transport=transport,
        )
    return NarrativeGenerator(built)
