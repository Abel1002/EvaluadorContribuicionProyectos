"""Narrativa cualitativa con Ollama local, fallback determinista y sanitizador (ISSUE-04)."""

from __future__ import annotations

import re
from collections.abc import Sequence
from urllib.parse import urlparse

import httpx

from repo_contrib.models import PersonNarrative

DEFAULT_OLLAMA_BASE_URL = "http://localhost:11434"
DEFAULT_OLLAMA_MODEL = "qwen3.5:9b"
DEFAULT_OLLAMA_TIMEOUT = 120.0
ALLOWED_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})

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
    """Limpia la salida del LLM para que use solo el nombre asignado y sea segura."""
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


class LocalNarrativeGenerator:
    """Cliente de Ollama local exclusivamente; degrada a narrativa de respaldo."""

    def __init__(
        self,
        *,
        base_url: str = DEFAULT_OLLAMA_BASE_URL,
        model: str = DEFAULT_OLLAMA_MODEL,
        timeout: float = DEFAULT_OLLAMA_TIMEOUT,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        normalized_url = (base_url or "").strip().rstrip("/")
        parsed = urlparse(normalized_url)
        host = (parsed.hostname or "").lower()
        if parsed.scheme not in {"http", "https"} or host not in ALLOWED_LOCAL_HOSTS:
            raise ValueError(
                "Ollama debe apuntar a un host local (localhost, 127.0.0.1 o ::1)."
            )
        normalized_model = (model or "").strip()
        if not normalized_model:
            raise ValueError("El nombre del modelo de Ollama no puede estar vacío.")
        if timeout <= 0:
            raise ValueError("El timeout debe ser positivo.")

        self.base_url = normalized_url
        self.model = normalized_model
        self.timeout = float(timeout)
        self._client = httpx.Client(timeout=self.timeout, transport=transport)

    def close(self) -> None:
        """Cierra el cliente HTTP subyacente."""
        self._client.close()

    def __enter__(self) -> LocalNarrativeGenerator:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _fallback(self, assigned_name: str) -> PersonNarrative:
        return PersonNarrative(
            assigned_name=assigned_name,
            contributions_summary=_fallback_summary(assigned_name),
        )

    def generate_narrative(
        self,
        assigned_name: str,
        context: str = "",
        *,
        forbidden_tokens: Sequence[str] = (),
    ) -> PersonNarrative:
        """Genera la narrativa de una persona o devuelve un respaldo determinista."""
        safe_name = assigned_name.strip()
        if not safe_name:
            raise ValueError("El nombre asignado no puede estar vacío.")

        tokens = [token for token in forbidden_tokens if token and token.strip()]
        safe_context = _scrub_input(context, safe_name, tokens)
        user_content = f"Nombre asignado: {safe_name}"
        if safe_context:
            user_content = f"{user_content}\n{safe_context}"

        payload = {
            "model": self.model,
            "stream": False,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_content},
            ],
        }
        try:
            response = self._client.post(f"{self.base_url}/api/chat", json=payload)
            if not 200 <= response.status_code < 300:
                return self._fallback(safe_name)
            data = response.json()
        except (httpx.HTTPError, ValueError):
            return self._fallback(safe_name)

        content = ""
        if isinstance(data, dict):
            message = data.get("message")
            if isinstance(message, dict):
                raw_content = message.get("content")
                if isinstance(raw_content, str):
                    content = raw_content

        summary = sanitize_narrative(
            content,
            assigned_name=safe_name,
            forbidden_tokens=tokens,
        )
        return PersonNarrative(
            assigned_name=safe_name,
            contributions_summary=summary,
        )
