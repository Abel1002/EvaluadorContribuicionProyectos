"""Proveedores LLM intercambiables: ollama, claude-cli y anthropic (ISSUE-06)."""

from __future__ import annotations

import json
import subprocess

import httpx
import pytest
import respx
from pydantic import ValidationError

from repo_contrib.config import LLMConfig, LLMProviderName
from repo_contrib.llm_providers import (
    AnthropicApiProvider,
    ClaudeCliProvider,
    LLMProvider,
    LLMProviderError,
    NarrativeGenerator,
    OllamaProvider,
    build_narrative_generator,
)
from repo_contrib.models import PersonNarrative

CHAT_URL = "http://localhost:11434/api/chat"
ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VERSION = "2023-06-01"
CONTEXT = "Alias crudos: ana-dev / ana@example.com. Categorías: backend (20 líneas, 75%)."
FORBIDDEN = ["ana-dev", "ana@example.com"]


class FakeClaude:
    """Sustituto de ``subprocess.run`` para la invocación de ``claude``."""

    def __init__(
        self,
        stdout: str = "",
        returncode: int = 0,
        exc: BaseException | None = None,
        stderr: str = "",
    ) -> None:
        self.stdout = stdout
        self.returncode = returncode
        self.exc = exc
        self.stderr = stderr
        self.calls: list[tuple[list[str], dict]] = []

    def __call__(self, args, **kwargs):
        self.calls.append((list(args), dict(kwargs)))
        if self.exc is not None:
            raise self.exc
        return subprocess.CompletedProcess(
            args,
            self.returncode,
            stdout=self.stdout,
            stderr=self.stderr,
        )


def _ollama_ok(content: str) -> httpx.Response:
    return httpx.Response(200, json={"message": {"role": "assistant", "content": content}})


def _anthropic_ok(*texts: str) -> httpx.Response:
    return httpx.Response(
        200,
        json={"content": [{"type": "text", "text": text} for text in texts]},
    )


# --- Configuración -----------------------------------------------------------


def test_llm_config_defaults_are_safe():
    config = LLMConfig()

    assert config.provider == LLMProviderName.OLLAMA
    assert config.model == "qwen3.5:9b"
    assert config.claude_model == "sonnet"
    assert config.anthropic_model == "claude-sonnet-5-5"
    assert config.ollama_url == "http://localhost:11434"
    assert config.timeout_seconds == 120.0


def test_llm_config_rejects_unknown_provider():
    with pytest.raises(ValidationError):
        LLMConfig(provider="openai")


def test_llm_config_rejects_unknown_keys():
    with pytest.raises(ValidationError):
        LLMConfig(provider="ollama", api_key="secreto")


def test_llm_config_timeout_must_be_positive():
    with pytest.raises(ValidationError):
        LLMConfig(timeout_seconds=0)


# --- Protocolo ---------------------------------------------------------------


def test_providers_satisfy_llm_protocol():
    ollama = OllamaProvider(base_url="http://localhost:11434", model="m", timeout=5)
    claude = ClaudeCliProvider(model="sonnet", timeout=5)
    anthropic = AnthropicApiProvider(model="claude-sonnet-5-5", timeout=5)
    try:
        assert isinstance(ollama, LLMProvider)
        assert isinstance(claude, LLMProvider)
        assert isinstance(anthropic, LLMProvider)
    finally:
        ollama.close()
        anthropic.close()


# --- OllamaProvider ----------------------------------------------------------


def test_ollama_provider_posts_chat_and_returns_raw_content():
    with respx.mock:
        route = respx.post(CHAT_URL).mock(
            return_value=_ollama_ok("Ana Pérez ha trabajado en backend.")
        )
        provider = OllamaProvider(base_url="http://localhost:11434", model="qwen3.5:9b", timeout=5)
        text = provider.complete("sistema", "Nombre asignado: Ana Pérez")

    assert text == "Ana Pérez ha trabajado en backend."
    body = json.loads(route.calls[0].request.content.decode("utf-8"))
    assert body["model"] == "qwen3.5:9b"
    assert body["stream"] is False
    assert [message["role"] for message in body["messages"]] == ["system", "user"]


def test_ollama_provider_rejects_non_local_url():
    with pytest.raises(ValueError):
        OllamaProvider(base_url="https://api.openai.com/v1", model="m", timeout=5)


# --- ClaudeCliProvider -------------------------------------------------------


def test_claude_cli_invokes_claude_with_list_args_and_no_shell(monkeypatch):
    fake = FakeClaude(stdout="Ana Pérez ha trabajado en backend.")
    monkeypatch.setattr("subprocess.run", fake)
    provider = ClaudeCliProvider(model="sonnet", timeout=120)

    text = provider.complete("sistema", "Nombre asignado: Ana Pérez")

    assert text == "Ana Pérez ha trabajado en backend."
    assert len(fake.calls) == 1
    args, kwargs = fake.calls[0]
    assert args == ["claude", "-p", "--model", "sonnet"]
    assert kwargs["capture_output"] is True
    assert kwargs["text"] is True
    assert kwargs["encoding"] == "utf-8"
    assert kwargs["timeout"] == 120
    assert kwargs.get("shell", False) is False
    assert "sistema" in kwargs["input"]
    assert "Nombre asignado: Ana Pérez" in kwargs["input"]


def test_claude_cli_missing_binary_falls_back(monkeypatch):
    monkeypatch.setattr("subprocess.run", FakeClaude(exc=FileNotFoundError("claude")))
    generator = NarrativeGenerator(ClaudeCliProvider(model="sonnet", timeout=5))

    result = generator.generate_narrative("Ana Pérez", CONTEXT)

    assert result.assigned_name == "Ana Pérez"
    assert "Ana Pérez" in result.contributions_summary
    assert "%" not in result.contributions_summary
    assert len(generator.warnings) == 1
    assert "Ana Pérez" in generator.warnings[0]


def test_claude_cli_timeout_falls_back(monkeypatch):
    timeout_exc = subprocess.TimeoutExpired(cmd=["claude"], timeout=5)
    monkeypatch.setattr("subprocess.run", FakeClaude(exc=timeout_exc))
    generator = NarrativeGenerator(ClaudeCliProvider(model="sonnet", timeout=5))

    result = generator.generate_narrative("Ana Pérez", CONTEXT)

    assert "Ana Pérez" in result.contributions_summary
    assert len(generator.warnings) == 1


def test_claude_cli_nonzero_exit_falls_back_without_leaking_stderr(monkeypatch):
    monkeypatch.setattr(
        "subprocess.run",
        FakeClaude(returncode=1, stderr="token interno XYZ-123 expirado"),
    )
    generator = NarrativeGenerator(ClaudeCliProvider(model="sonnet", timeout=5))

    result = generator.generate_narrative("Ana Pérez", CONTEXT)

    assert "Ana Pérez" in result.contributions_summary
    assert "XYZ-123" not in result.contributions_summary
    assert "XYZ-123" not in " ".join(generator.warnings)


# --- AnthropicApiProvider ----------------------------------------------------


def test_anthropic_posts_messages_with_api_key_header(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "clave-de-prueba")
    with respx.mock:
        route = respx.post(ANTHROPIC_URL).mock(
            return_value=_anthropic_ok("Ana Pérez ha trabajado en backend.")
        )
        provider = AnthropicApiProvider(model="claude-sonnet-5-5", timeout=5)
        text = provider.complete("sistema", "Nombre asignado: Ana Pérez")

    assert text == "Ana Pérez ha trabajado en backend."
    request = route.calls[0].request
    assert request.headers["x-api-key"] == "clave-de-prueba"
    assert request.headers["anthropic-version"] == ANTHROPIC_VERSION
    body = json.loads(request.content.decode("utf-8"))
    assert body["model"] == "claude-sonnet-5-5"
    assert body["system"] == "sistema"
    assert body["messages"] == [{"role": "user", "content": "Nombre asignado: Ana Pérez"}]
    assert body["max_tokens"] > 0


def test_anthropic_joins_text_blocks(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "clave-de-prueba")
    with respx.mock:
        respx.post(ANTHROPIC_URL).mock(
            return_value=_anthropic_ok("Ana Pérez trabajó", "en backend.")
        )
        text = AnthropicApiProvider(model="claude-sonnet-5-5", timeout=5).complete("s", "u")

    assert text == "Ana Pérez trabajó en backend."


def test_anthropic_missing_key_falls_back_without_network(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with respx.mock(assert_all_called=False) as mock:
        route = mock.post(ANTHROPIC_URL).mock(return_value=_anthropic_ok("no debería llamarse"))
        generator = NarrativeGenerator(AnthropicApiProvider(model="claude-sonnet-5-5", timeout=5))
        result = generator.generate_narrative("Ana Pérez", CONTEXT)

    assert route.called is False
    assert "Ana Pérez" in result.contributions_summary
    assert len(generator.warnings) == 1


def test_anthropic_http_error_falls_back(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "clave-de-prueba")
    with respx.mock:
        respx.post(ANTHROPIC_URL).mock(
            return_value=httpx.Response(500, json={"error": "interno"})
        )
        generator = NarrativeGenerator(AnthropicApiProvider(model="claude-sonnet-5-5", timeout=5))
        result = generator.generate_narrative("Ana Pérez", CONTEXT)

    assert "Ana Pérez" in result.contributions_summary
    assert "interno" not in result.contributions_summary
    assert len(generator.warnings) == 1


# --- Flujo común: scrub previo y sanitizador posterior ------------------------


def _prompt_text(messages_or_text) -> str:
    if isinstance(messages_or_text, str):
        return messages_or_text
    return " ".join(message["content"] for message in messages_or_text)


@pytest.mark.parametrize("provider_name", ["ollama", "claude-cli", "anthropic"])
def test_all_providers_scrub_prompt_and_sanitize_output(provider_name, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "clave-de-prueba")
    reply = "Ana Pérez trabajó en backend con ana-dev (ana@example.com) en un 75% del total."
    sent: list[str] = []

    def record_ollama(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        sent.append(_prompt_text(body["messages"]))
        return _ollama_ok(reply)

    def record_anthropic(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        sent.append(body["system"] + " " + _prompt_text(body["messages"]))
        return _anthropic_ok(reply)

    fake_claude = FakeClaude(stdout=reply)

    def record_claude(args, **kwargs):
        sent.append(kwargs["input"])
        return fake_claude(args, **kwargs)

    monkeypatch.setattr("subprocess.run", record_claude)

    with respx.mock:
        respx.post(CHAT_URL).mock(side_effect=record_ollama)
        respx.post(ANTHROPIC_URL).mock(side_effect=record_anthropic)
        generator = build_narrative_generator(
            LLMConfig(),
            provider=LLMProviderName(provider_name),
        )
        with generator:
            result = generator.generate_narrative(
                "Ana Pérez",
                CONTEXT,
                forbidden_tokens=FORBIDDEN,
            )

    assert len(sent) == 1
    prompt = sent[0].lower()
    assert "ana-dev" not in prompt
    assert "ana@example.com" not in prompt
    assert "%" not in sent[0]
    assert "Ana Pérez" in sent[0]

    summary = result.contributions_summary
    assert "Ana Pérez" in summary
    assert "ana-dev" not in summary.lower()
    assert "@" not in summary
    assert "%" not in summary
    assert "backend" in summary


# --- Resolución desde configuración -------------------------------------------


def test_build_narrative_generator_resolves_model_per_provider():
    claude = build_narrative_generator(LLMConfig(), provider=LLMProviderName.CLAUDE_CLI)
    anthropic = build_narrative_generator(LLMConfig(), provider=LLMProviderName.ANTHROPIC)
    ollama = build_narrative_generator(LLMConfig())
    overridden = build_narrative_generator(
        LLMConfig(),
        provider=LLMProviderName.OLLAMA,
        model="llama3.2:3b",
    )
    try:
        assert claude.provider.name == "claude-cli"
        assert claude.provider.model == "sonnet"
        assert anthropic.provider.name == "anthropic"
        assert anthropic.provider.model == "claude-sonnet-5-5"
        assert ollama.provider.name == "ollama"
        assert ollama.provider.model == "qwen3.5:9b"
        assert overridden.provider.model == "llama3.2:3b"
    finally:
        for generator in (claude, anthropic, ollama, overridden):
            generator.close()


def test_build_narrative_generator_uses_yaml_provider_when_no_override():
    llm = LLMConfig(provider=LLMProviderName.CLAUDE_CLI, timeout_seconds=30)

    generator = build_narrative_generator(llm)

    try:
        assert generator.provider.name == "claude-cli"
        assert generator.provider.model == "sonnet"
        assert generator.provider.timeout == 30.0
    finally:
        generator.close()


def test_narrative_generator_returns_persons_narrative_type(monkeypatch):
    monkeypatch.setattr("subprocess.run", FakeClaude(stdout="Ana Pérez trabajó en backend."))
    generator = NarrativeGenerator(ClaudeCliProvider(model="sonnet", timeout=5))

    result = generator.generate_narrative("Ana Pérez", CONTEXT)

    assert isinstance(result, PersonNarrative)
    assert generator.warnings == []


def test_llm_provider_error_is_public_runtime_error():
    assert issubclass(LLMProviderError, RuntimeError)
