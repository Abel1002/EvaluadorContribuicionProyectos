"""Tests de narrativa cualitativa con Ollama local y sanitizador (ISSUE-04)."""

from __future__ import annotations

import json

import httpx
import pytest
import respx

from repo_contrib.models import PersonNarrative
from repo_contrib.ollama_client import (
    DEFAULT_OLLAMA_BASE_URL,
    DEFAULT_OLLAMA_MODEL,
    DEFAULT_OLLAMA_TIMEOUT,
    LocalNarrativeGenerator,
    sanitize_narrative,
)

CHAT_URL = "http://localhost:11434/api/chat"


def _chat_response(content: str) -> httpx.Response:
    return httpx.Response(
        200,
        json={"model": DEFAULT_OLLAMA_MODEL, "message": {"role": "assistant", "content": content}},
    )


def test_defaults_use_local_ollama_and_qwen_model():
    assert DEFAULT_OLLAMA_BASE_URL == "http://localhost:11434"
    assert DEFAULT_OLLAMA_MODEL == "qwen3.5:9b"
    assert DEFAULT_OLLAMA_TIMEOUT == 120.0

    with LocalNarrativeGenerator() as generator:
        assert generator.base_url == "http://localhost:11434"
        assert generator.model == "qwen3.5:9b"
        assert generator.timeout == 120.0


def test_generate_narrative_posts_to_api_chat_with_non_streaming_payload():
    content = "Ana Pérez ha trabajado en la interfaz y en la integración de servicios."
    with respx.mock:
        route = respx.post(CHAT_URL).mock(return_value=_chat_response(content))
        with LocalNarrativeGenerator() as generator:
            result = generator.generate_narrative(
                "Ana Pérez",
                "Categorías: frontend, conexiones_api_servidores. 20 líneas cambiadas.",
            )

    assert isinstance(result, PersonNarrative)
    assert result.assigned_name == "Ana Pérez"
    assert "interfaz" in result.contributions_summary
    assert len(route.calls) == 1
    request_body = json.loads(route.calls[0].request.content.decode("utf-8"))
    assert request_body["model"] == "qwen3.5:9b"
    assert request_body["stream"] is False
    messages = request_body["messages"]
    assert [message["role"] for message in messages] == ["system", "user"]
    system_prompt = messages[0]["content"].lower()
    assert "español" in system_prompt
    assert "porcentaje" in system_prompt
    assert "nombre asignado" in system_prompt
    assert messages[1]["content"].startswith("Nombre asignado: Ana Pérez")
    assert "frontend" in messages[1]["content"]


def test_model_is_configurable():
    with respx.mock:
        route = respx.post(CHAT_URL).mock(
            return_value=_chat_response("Ana Pérez ha contribuido en backend.")
        )
        with LocalNarrativeGenerator(model="llama3.2:3b") as generator:
            assert generator.model == "llama3.2:3b"
            result = generator.generate_narrative("Ana Pérez", "Categorías: backend.")

    assert "backend" in result.contributions_summary
    request_body = json.loads(route.calls[0].request.content.decode("utf-8"))
    assert request_body["model"] == "llama3.2:3b"


@pytest.mark.parametrize(
    "base_url",
    [
        "http://api.openai.com/v1",
        "https://example.com",
        "http://10.0.0.5:11434",
        "not-a-url",
    ],
)
def test_rejects_non_local_base_url(base_url: str):
    with pytest.raises(ValueError):
        LocalNarrativeGenerator(base_url=base_url)


def test_accepts_localhost_and_loopback_base_url():
    for url in (
        "http://localhost:11434",
        "http://127.0.0.1:11434",
        "http://[::1]:11434",
        "http://localhost:11434/",
    ):
        with LocalNarrativeGenerator(base_url=url) as generator:
            assert generator.base_url == url.rstrip("/")


def test_timeout_falls_back_cleanly():
    with respx.mock:
        route = respx.post(CHAT_URL).mock(side_effect=httpx.ReadTimeout("timeout"))
        with LocalNarrativeGenerator(timeout=1.5) as generator:
            result = generator.generate_narrative("Ana Pérez", "Categorías: backend.")

    assert route.called
    assert result.assigned_name == "Ana Pérez"
    assert "Ana Pérez" in result.contributions_summary
    assert "%" not in result.contributions_summary
    assert "timeout" not in result.contributions_summary.lower()


def test_unavailable_connection_falls_back_cleanly():
    with respx.mock:
        respx.post(CHAT_URL).mock(side_effect=httpx.ConnectError("connection refused"))
        with LocalNarrativeGenerator() as generator:
            result = generator.generate_narrative("Luis Gómez", "Categorías: frontend.")

    assert result.assigned_name == "Luis Gómez"
    assert "Luis Gómez" in result.contributions_summary
    assert "%" not in result.contributions_summary


def test_http_error_falls_back_cleanly():
    with respx.mock:
        respx.post(CHAT_URL).mock(return_value=httpx.Response(503, json={"error": "loading"}))
        with LocalNarrativeGenerator() as generator:
            result = generator.generate_narrative("María López", "Categorías: backend.")

    assert result.assigned_name == "María López"
    assert "María López" in result.contributions_summary
    assert "loading" not in result.contributions_summary


def test_invalid_response_falls_back_cleanly():
    with respx.mock:
        respx.post(CHAT_URL).mock(
            side_effect=[
                httpx.Response(200, text="not-json"),
                httpx.Response(200, json={"message": {}}),
                httpx.Response(200, json={"message": {"content": "   "}}),
            ]
        )
        with LocalNarrativeGenerator() as generator:
            results = [
                generator.generate_narrative("Ana Pérez", "Categorías: backend.")
                for _ in range(3)
            ]

    for result in results:
        assert result.assigned_name == "Ana Pérez"
        assert "Ana Pérez" in result.contributions_summary
        assert "%" not in result.contributions_summary


def test_sanitizer_removes_raw_usernames_and_emails():
    text = (
        "Ana Pérez (@ana-dev, ana@example.com) ha trabajado con ana-dev "
        "en la API del proyecto."
    )

    sanitized = sanitize_narrative(
        text,
        assigned_name="Ana Pérez",
        forbidden_tokens=["ana-dev", "ana@example.com", "ana"],
    )

    assert "Ana Pérez" in sanitized
    assert "ana-dev" not in sanitized.lower()
    assert "@" not in sanitized
    assert "example.com" not in sanitized.lower()
    assert "API" in sanitized


def test_sanitizer_removes_llm_percentages():
    text = "Ana Pérez contribuyó en un 75% al backend y un 12,5 % al frontend."

    sanitized = sanitize_narrative(text, assigned_name="Ana Pérez")

    assert "Ana Pérez" in sanitized
    assert "%" not in sanitized
    assert "75" not in sanitized
    assert "12,5" not in sanitized
    assert "backend" in sanitized


def test_sanitizer_forces_assigned_name_when_missing():
    sanitized = sanitize_narrative(
        "El contribuidor ha trabajado en la interfaz.",
        assigned_name="Ana Pérez",
    )

    assert "Ana Pérez" in sanitized
    assert "interfaz" in sanitized


def test_sanitizer_preserves_assigned_name_containing_raw_username():
    sanitized = sanitize_narrative(
        "Ana Pérez ha trabajado en backend con ana.",
        assigned_name="Ana Pérez",
        forbidden_tokens=["ana"],
    )

    assert "Ana Pérez" in sanitized
    assert "ha trabajado en backend" in sanitized


def test_sanitizer_drops_conversational_preamble():
    sanitized = sanitize_narrative(
        "¡Claro! Aquí tienes el análisis:\nAna Pérez ha trabajado en backend.",
        assigned_name="Ana Pérez",
    )

    assert sanitized.startswith("Ana Pérez")
    assert "claro" not in sanitized.lower()
    assert "aquí tienes" not in sanitized.lower()


def test_generate_narrative_scrubs_forbidden_tokens_from_prompt():
    with respx.mock:
        route = respx.post(CHAT_URL).mock(
            return_value=_chat_response("Ana Pérez ha trabajado en frontend.")
        )
        with LocalNarrativeGenerator() as generator:
            generator.generate_narrative(
                "Ana Pérez",
                "Alias crudos: aperez91 / aperez91@example.com. Categorías: frontend.",
                forbidden_tokens=["aperez91", "aperez91@example.com"],
            )

    request_body = json.loads(route.calls[0].request.content.decode("utf-8"))
    prompt_text = " ".join(message["content"] for message in request_body["messages"])
    assert "Ana Pérez" in prompt_text
    assert "aperez91" not in prompt_text.lower()
    assert "example.com" not in prompt_text.lower()
    assert "frontend" in prompt_text


def test_non_local_request_is_never_sent():
    with respx.mock:
        route = respx.post("https://api.openai.com/v1/chat/completions").mock(
            return_value=httpx.Response(200, json={})
        )
        with pytest.raises(ValueError):
            LocalNarrativeGenerator(base_url="https://api.openai.com/v1")

    assert len(route.calls) == 0
