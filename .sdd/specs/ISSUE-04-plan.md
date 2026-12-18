# ISSUE-04 Plan: Narrativa Cualitativa con Ollama Local + Sanitizador Determinista

**Estado:** `Approved`
**Spec base:** `.sdd/specs/ISSUE-04.md` (esta versión prevalece sobre el borrador antiguo)
**Depende de:** ISSUE-01 (`PersonNarrative`), ISSUE-02, ISSUE-03

---

## 1. Alcance

1. Única vía de inferencia: **Ollama local** en `http://localhost:11434/api/chat`
   mediante `httpx`, con modelo configurable (por defecto `qwen3.5:9b`) y
   `stream: false`. Prohibidas APIs de IA en la nube.
2. Validación estricta de URL local: solo `localhost`, `127.0.0.1` o `::1`;
   cualquier otro host lanza `ValueError`.
3. Timeout por defecto de 120 s. Cualquier indisponibilidad (conexión rechazada,
   timeout, HTTP no 2xx, JSON inválido o respuesta sin contenido) degrada a una
   narrativa de respaldo determinista en español, sin lanzar excepción.
4. Prompt en español con **solo el nombre asignado** y contexto previamente
   anonimizado. El LLM nunca calcula porcentajes ni recibe usernames/emails crudos.
5. Sanitizador determinista post-LLM:
   - Protege las apariciones del nombre asignado.
   - Elimina emails, tokens crudos prohibidos (`username`, alias, etc.), porcentajes
     (`123,45 %`, `50%`) y preámbulos conversacionales.
   - Garantiza que el nombre asignado aparezca en la narrativa final; si el texto
     queda vacío, usa el respaldo determinista.
6. Sin cambios en `models.py` ni `config.py`. Sin red en tests (todo con `respx`).

---

## 2. Archivos (1 de producción + 1 de test)

```text
src/repo_contrib/
└── ollama_client.py     # LocalNarrativeGenerator, sanitize_narrative, fallback
tests/
└── test_ollama_client.py
```

---

## 3. Contratos de `ollama_client.py`

```python
DEFAULT_OLLAMA_BASE_URL = "http://localhost:11434"
DEFAULT_OLLAMA_MODEL = "qwen3.5:9b"
DEFAULT_OLLAMA_TIMEOUT = 120.0
ALLOWED_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})

def sanitize_narrative(
    text: str,
    *,
    assigned_name: str,
    forbidden_tokens: Sequence[str] = (),
) -> str: ...

class LocalNarrativeGenerator:
    def __init__(
        self,
        *,
        base_url: str = DEFAULT_OLLAMA_BASE_URL,
        model: str = DEFAULT_OLLAMA_MODEL,
        timeout: float = DEFAULT_OLLAMA_TIMEOUT,
        transport: httpx.BaseTransport | None = None,
    ) -> None: ...

    def generate_narrative(
        self,
        assigned_name: str,
        context: str = "",
        *,
        forbidden_tokens: Sequence[str] = (),
    ) -> PersonNarrative: ...

    def close(self) -> None: ...
    def __enter__(self) -> "LocalNarrativeGenerator": ...
    def __exit__(self, *exc: object) -> None: ...
```

### Petición HTTP

`POST <base_url>/api/chat` con JSON:

```json
{
  "model": "<model>",
  "stream": false,
  "messages": [
    {"role": "system", "content": "<instrucciones en español>"},
    {"role": "user", "content": "Nombre asignado: <assigned_name>\n<contexto>"}
  ]
}
```

El system prompt exige español, uso exclusivo del nombre asignado, prohibición de
inventar porcentajes y de mencionar usernames/emails.

### Respuesta y degradación

- Se lee `response.json()["message"]["content"]`.
- Se sanitiza con `sanitize_narrative(...)`.
- Cualquier `httpx.HTTPError`, timeout, estado != 2xx, JSON inválido o contenido
  vacío/ausente devuelve `PersonNarrative` con resumen de respaldo:
  `"<assigned_name> ha contribuido al proyecto con cambios técnicos distribuidos
  en las áreas identificadas por el análisis determinista."`
- El contexto enviado al modelo se limpia antes: se eliminan emails y tokens
  prohibidos para no filtrar identidades crudas.

### Sanitizador

1. Valida `assigned_name` no vacío (lanza `ValueError`).
2. Enmascara el nombre asignado para no destruirlo al borrar tokens crudos.
3. Elimina emails, tokens prohibidos (insensible a mayúsculas, con o sin `@`),
   expresiones porcentuales y preámbulos tipo "¡Claro!" / "Aquí tienes...".
4. Colapsa espacios y restaura el nombre asignado.
5. Si el texto resulta vacío devuelve el respaldo; si no contiene el nombre
   asignado lo antepone como `"<assigned_name>: <texto>"`.

---

## 4. Tests TDD (`tests/test_ollama_client.py`)

1. `test_defaults_use_local_ollama_and_qwen_model`
2. `test_generate_narrative_posts_to_api_chat_with_non_streaming_payload`
3. `test_model_is_configurable`
4. `test_rejects_non_local_base_url`
5. `test_accepts_localhost_and_loopback_base_url`
6. `test_timeout_falls_back_cleanly`
7. `test_unavailable_connection_falls_back_cleanly`
8. `test_http_error_falls_back_cleanly`
9. `test_invalid_response_falls_back_cleanly`
10. `test_sanitizer_removes_raw_usernames_and_emails`
11. `test_sanitizer_removes_llm_percentages`
12. `test_sanitizer_forces_assigned_name_when_missing`
13. `test_sanitizer_preserves_assigned_name_containing_raw_username`
14. `test_generate_narrative_scrubs_forbidden_tokens_from_prompt`
15. `test_non_local_request_is_never_sent`

---

## 5. Criterios de aceptación

- [ ] Solo host local; URL remota rechazada antes de crear/enviar petición.
- [ ] `POST /api/chat`, `stream: false`, modelo configurable por defecto `qwen3.5:9b`.
- [ ] Timeout 120 s por defecto y respaldo determinista ante cualquier fallo.
- [ ] Prompt y narrativa sin usernames/emails crudos; solo nombre asignado.
- [ ] Sin porcentajes calculados por el LLM en la narrativa final.
- [ ] `pytest` y `ruff check .` en verde; máximo 5 archivos de producción (se usa 1).

**Fin del plan ISSUE-04 — Estado: Approved**
