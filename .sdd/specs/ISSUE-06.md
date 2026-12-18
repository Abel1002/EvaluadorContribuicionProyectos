# ISSUE-06: Proveedor LLM configurable (`ollama` por defecto, `claude-cli`, `anthropic`)

**Estado:** `Approved`
**Depende de:** ISSUE-04 (narrativa y sanitizador), ISSUE-05 (CLI y PDF)
**ADR:** `.sdd/adr/ADR-004-pluggable-llm-providers.md`
**Gobernanza actualizada:** `AGENTS.md` §3 (proveedores opcionales en la nube solo por elección explícita)

---

## 1. Resumen

La narrativa cualitativa de cada contribuidor puede generarse con uno de tres
proveedores, elegido por CLI (`--provider`) o por YAML (`llm.provider`):

| Proveedor   | Transporte                                   | Modelo por defecto | Uso                         |
|-------------|----------------------------------------------|--------------------|-----------------------------|
| `ollama`    | `POST http://localhost:11434/api/chat`       | `qwen3.5:9b`       | Por defecto, 100 % local    |
| `claude-cli`| `subprocess.run(["claude", "-p", "--model", m])` | `sonnet`        | Suscripción local de Claude Code |
| `anthropic` | `POST https://api.anthropic.com/v1/messages` | `claude-sonnet-5-5`| API opcional, requiere `ANTHROPIC_API_KEY` |

Los porcentajes, los conteos y la estructura del PDF **no cambian**. El LLM sigue sin
calcular nada numérico.

## 2. Objetivo

- Configuración opcional `llm:` en `config/categories_and_bots.yaml` con defaults seguros.
- Interfaz común `LLMProvider` con tres implementaciones.
- Un único flujo `scrub → proveedor → sanitizador → fallback` para los tres proveedores.
- Flag `--provider` en `repo-contrib analyze`; si se elige `claude-cli` sin `--model`,
  se usa `llm.claude_model`.
- Cualquier fallo de proveedor (no instalado, timeout, HTTP de error, sin clave,
  salida vacía) produce el texto de respaldo y **no** rompe el PDF.

## 3. Configuración YAML

Bloque opcional; si falta, se usan los defaults de `LLMConfig`.

```yaml
llm:
  provider: "ollama"              # ollama | claude-cli | anthropic
  model: "qwen3.5:9b"             # modelo de Ollama
  claude_model: "sonnet"          # alias de modelo para claude-cli
  anthropic_model: "claude-sonnet-5-5"  # modelo para la API de Anthropic
  ollama_url: "http://localhost:11434"
  timeout_seconds: 120
```

Reglas de validación (`LLMConfig`, Pydantic v2, `extra="forbid"`):
- `provider` solo admite `ollama`, `claude-cli`, `anthropic`; cualquier otro valor es
  `ValidationError`.
- `timeout_seconds > 0`.
- Claves desconocidas dentro de `llm:` son `ValidationError`.
- `ConfigLoader` acepta el bloque `llm` (opcional) y sigue rechazando claves
  desconocidas en el nivel raíz.

## 4. Precedencia y resolución

| Parámetro   | Prioridad                                                                 |
|-------------|---------------------------------------------------------------------------|
| `provider`  | `--provider` > `llm.provider` > `ollama`                                  |
| `model`     | `--model` > modelo del proveedor resuelto (`model` / `claude_model` / `anthropic_model`) |
| `ollama_url`| `--ollama-url` > `llm.ollama_url`                                         |
| `timeout`   | `--ollama-timeout` > `llm.timeout_seconds`                                |

Ejemplo: `--provider claude-cli` sin `--model` → modelo `sonnet`.

## 5. Contratos

```python
# config.py
class LLMProviderName(StrEnum):
    OLLAMA = "ollama"
    CLAUDE_CLI = "claude-cli"
    ANTHROPIC = "anthropic"

class LLMConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: LLMProviderName = LLMProviderName.OLLAMA
    model: str = "qwen3.5:9b"
    claude_model: str = "sonnet"
    anthropic_model: str = "claude-sonnet-5-5"
    ollama_url: str = "http://localhost:11434"
    timeout_seconds: float = Field(default=120.0, gt=0)

class ConfigLoader(BaseModel):
    ...
    llm: LLMConfig = Field(default_factory=LLMConfig)

# llm_providers.py
class LLMProviderError(RuntimeError): ...

@runtime_checkable
class LLMProvider(Protocol):
    name: str
    def complete(self, system_prompt: str, user_content: str) -> str: ...

class OllamaProvider:        # name="ollama"
    def __init__(self, *, base_url, model, timeout, transport=None) -> None: ...
    def complete(self, system_prompt, user_content) -> str: ...

class ClaudeCliProvider:     # name="claude-cli"
    def __init__(self, *, model, timeout) -> None: ...
    def complete(self, system_prompt, user_content) -> str: ...

class AnthropicApiProvider:  # name="anthropic"
    def __init__(self, *, model, timeout, api_key_env="ANTHROPIC_API_KEY", transport=None) -> None: ...
    def complete(self, system_prompt, user_content) -> str: ...

class NarrativeGenerator:
    def __init__(self, provider: LLMProvider) -> None: ...
    warnings: list[str]
    def generate_narrative(self, assigned_name, context="", *, forbidden_tokens=()) -> PersonNarrative: ...
    def close(self) -> None: ...
    def __enter__ / __exit__

def build_narrative_generator(
    llm: LLMConfig,
    *,
    provider: LLMProviderName | None = None,
    model: str | None = None,
    ollama_url: str | None = None,
    timeout: float | None = None,
) -> NarrativeGenerator: ...

# ollama_client.py (compatibilidad ISSUE-04/05)
class LocalNarrativeGenerator: ...   # envuelve OllamaProvider; mismas firmas que antes
def sanitize_narrative(...): ...     # re-exportado desde llm_providers
```

### Comportamiento de los proveedores

- **OllamaProvider:** `POST {base_url}/api/chat` con `{"model", "stream": false,
  "messages": [system, user]}`. Lee `message.content`. Solo acepta hosts locales
  (`localhost`, `127.0.0.1`, `::1`), como hasta ahora.
- **ClaudeCliProvider:** `subprocess.run(["claude", "-p", "--model", model],
  input=f"{system_prompt}\n\n{user_content}", capture_output=True, text=True,
  encoding="utf-8", timeout=timeout)`. Sin `shell=True`. Errores:
  - `FileNotFoundError` / `OSError` (no instalado) → `LLMProviderError`.
  - `subprocess.TimeoutExpired` → `LLMProviderError`.
  - `returncode != 0` → `LLMProviderError` (el `stderr` no se propaga al texto).
  - `stdout` vacío → texto vacío, que el sanitizador convierte en respaldo.
- **AnthropicApiProvider:** `POST https://api.anthropic.com/v1/messages` con
  cabeceras `x-api-key`, `anthropic-version: 2023-06-01`, `content-type:
  application/json` y cuerpo `{"model", "max_tokens": 512, "system", "messages":
  [{"role": "user", "content": user_content}]}`. Lee y concatena los bloques
  `{"type": "text"}` de `content`. Sin `ANTHROPIC_API_KEY` no hay llamada de red y se
  eleva `LLMProviderError`. HTTP no 2xx, error de red, JSON inválido o timeout →
  `LLMProviderError`.

## 6. Flujo común de narrativa (los tres proveedores)

1. `safe_name = assigned_name.strip()`; vacío → `ValueError` (igual que antes).
2. `safe_context = _scrub_input(context, safe_name, forbidden_tokens)`: enmascara el
   nombre, elimina emails, alias crudos y porcentajes.
3. `provider.complete(SYSTEM_PROMPT, "Nombre asignado: ...\n<contexto saneado>")`.
4. Cualquier `LLMProviderError` o excepción de `httpx` → respaldo determinista y aviso
   en `generator.warnings` con formato `"<nombre>: narrativa de respaldo (<motivo>)"`.
5. `sanitize_narrative(content, assigned_name=..., forbidden_tokens=...)`. Es el **mismo**
   sanitizador para los tres proveedores.

## 7. Archivos de producción (4)

```text
src/repo_contrib/
├── config.py          # LLMProviderName, LLMConfig, ConfigLoader.llm, defaults DEFAULT_*
├── llm_providers.py   # NUEVO: Protocol, 3 proveedores, NarrativeGenerator, build_narrative_generator, sanitizador
├── ollama_client.py   # capa de compatibilidad: LocalNarrativeGenerator + re-exportes
└── cli.py             # --provider, resolución de modelo/URL/timeout, aviso de proveedor
config/categories_and_bots.yaml   # bloque llm: (configuración, no código)
```

## 8. Plan TDD

Orden obligatorio: tests en rojo → commit → implementación mínima en verde → `pytest` y
`ruff check .` en verde.

### `tests/test_llm_providers.py` (nuevo)

1. `test_llm_config_defaults_are_safe`
2. `test_llm_config_rejects_unknown_provider`
3. `test_llm_config_rejects_unknown_keys`
4. `test_llm_config_timeout_must_be_positive`
5. `test_ollama_provider_posts_chat_and_returns_raw_content` (`respx`)
6. `test_ollama_provider_rejects_non_local_url`
7. `test_claude_cli_invokes_claude_with_list_args_and_no_shell` (`subprocess.run` simulado)
8. `test_claude_cli_missing_binary_falls_back`
9. `test_claude_cli_timeout_falls_back`
10. `test_claude_cli_nonzero_exit_falls_back_without_leaking_stderr`
11. `test_anthropic_posts_messages_with_api_key_header` (`respx`)
12. `test_anthropic_missing_key_falls_back_without_network` (0 llamadas)
13. `test_anthropic_http_error_falls_back` (`respx`, 500)
14. `test_anthropic_joins_text_blocks`
15. `test_all_providers_scrub_prompt_and_sanitize_output` (parametrizado sobre los 3:
    el prompt enviado no contiene usernames, emails ni porcentajes; la respuesta
    simulada con `ana-dev`, `ana@example.com` y `75%` sale limpia)
16. `test_build_narrative_generator_resolves_model_per_provider`
17. `test_build_narrative_generator_uses_yaml_provider_when_no_override`
18. `test_providers_satisfy_protocol` (`isinstance` con `runtime_checkable`)

### `tests/test_config.py` (ampliado)

19. `test_config_yaml_llm_block_loads_defaults` (usa `config/categories_and_bots.yaml`)

### `tests/test_cli.py` (ampliado)

20. `test_help_shows_provider_option`
21. `test_cli_rejects_unknown_provider` (exit code distinto de 0)
22. `test_cli_claude_cli_without_model_uses_claude_model` (fake `subprocess.run` que
    registra `["claude", "-p", "--model", "sonnet"]` y delega `git` en `FakeGit`)
23. `test_cli_anthropic_without_key_generates_pdf_with_fallback` (sin red)

Los tests de `tests/test_ollama_client.py` (ISSUE-04) **no se modifican** y deben
seguir pasando: son la regresión de la capa de compatibilidad.

## 9. Criterios de aceptación

- [ ] `repo-contrib analyze ... --provider ollama|claude-cli|anthropic` disponible.
- [ ] Sin `--provider` y sin `llm:` en el YAML, el proveedor es `ollama` y el comportamiento es idéntico al de ISSUE-05.
- [ ] `--provider claude-cli` sin `--model` invoca `claude -p --model sonnet` como lista de argumentos, sin `shell=True`.
- [ ] Cualquier fallo de proveedor produce el texto de respaldo y el PDF se genera.
- [ ] Los tres proveedores pasan por el mismo scrub previo y el mismo sanitizador posterior.
- [ ] Los porcentajes siguen calculándose solo en Python (sin cambios en `percentage_engine.py`).
- [ ] `pytest` y `ruff check .` en verde; máximo 4 archivos de producción tocados (4 incluido `llm_providers.py` nuevo).
- [ ] README documenta `--provider ollama` y `--provider claude-cli`, y avisa de que `claude-cli` y `anthropic` envían el prompt saneado a la nube.

## 10. Notas de seguridad y privacidad

- El prompt se sanea antes de salir del proceso, para cualquier proveedor. Contiene
  solo nombres asignados, conteos de líneas y categorías.
- `claude-cli` y `anthropic` son servicios en la nube. Solo se usan por elección
  explícita; el flag `--provider` deja constancia en la salida de qué proveedor y
  modelo se usan.
- La clave `ANTHROPIC_API_KEY` se lee del entorno. Nunca se escribe en YAML, logs ni PDF.
- Los mensajes de aviso no incluyen el prompt ni la salida del proveedor, solo el
  nombre asignado y el tipo de error.

**Fin de la spec ISSUE-06 — Estado: Approved**
