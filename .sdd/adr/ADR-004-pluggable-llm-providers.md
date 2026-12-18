# ADR-004: Proveedores LLM intercambiables (ollama, claude-cli, anthropic)

**Estado:** Accepted
**Issue:** ISSUE-06
**Supersede parcialmente:** ADR-003 y la regla "solo local" de AGENTS.md §3 (sección
ampliada, no eliminada: Ollama sigue siendo el valor por defecto).

## Contexto

La narrativa cualitativa (ISSUE-04/05) se genera solo contra Ollama local. Hay
usuarios que no tienen Ollama operativo o que prefieren usar su suscripción de
Claude Code o una API key de Anthropic. Necesitamos un punto de extensión que
permita elegir el proveedor sin tocar la lógica de análisis ni relajar las reglas de
determinismo y privacidad.

## Decisión

1. **Interfaz común** `LLMProvider` (`typing.Protocol`) con un único método
   `complete(system_prompt: str, user_content: str) -> str`. Los errores de
   infraestructura se elevan como `LLMProviderError`.
2. **Tres implementaciones** en `src/repo_contrib/llm_providers.py`:
   - `OllamaProvider`: `POST http://localhost:11434/api/chat` (sin streaming). Mantiene
     la restricción a hosts locales.
   - `ClaudeCliProvider`: `subprocess.run(["claude", "-p", "--model", model],
     input=prompt, capture_output=True, text=True, encoding="utf-8", timeout=...)`.
     Nunca `shell=True`.
   - `AnthropicApiProvider`: `httpx` a `https://api.anthropic.com/v1/messages` con
     cabecera `x-api-key` leída de `ANTHROPIC_API_KEY`. Sin clave, no hay llamada de red.
3. **Flujo único** `NarrativeGenerator` para los tres proveedores:
   `scrub(prompt) → provider.complete → sanitize_narrative → PersonNarrative`.
   Cualquier `LLMProviderError` o excepción de red se convierte en el texto de
   respaldo determinista y en un aviso (`warnings`) que solo contiene el nombre
   asignado y el tipo de error, nunca el prompt.
4. **Selección y defaults:** precedencia `--provider` > `llm.provider` del YAML >
   `ollama`. El modelo se resuelve por proveedor: `--model` explícito, o
   `llm.model` (ollama), `llm.claude_model` (claude-cli, `sonnet`),
   `llm.anthropic_model` (anthropic, `claude-sonnet-5-5`).
5. **Configuración** en el bloque opcional `llm:` de
   `config/categories_and_bots.yaml`, validado con Pydantic (`extra="forbid"`).

## Alternativas consideradas

- **Un módulo por proveedor con clases independientes:** descartado; duplicaría el
  scrub y el sanitizador y permitiría divergencias de privacidad entre proveedores.
- **Fallback automático de Ollama a la nube:** descartado; violaría que la nube solo
  se use por elección explícita del usuario.
- **SDK oficial de Anthropic:** descartado para mantener el stack fijo
  (`httpx`, `subprocess`) y no añadir dependencias.

## Consecuencias

- Los porcentajes siguen siendo 100% deterministas en Python: ningún proveedor los
  calcula ni los recibe como salida.
- `claude-cli` y `anthropic` envían el prompt **ya saneado** (sin usernames, emails,
  alias crudos ni porcentajes; solo nombres asignados y conteos de líneas por
  categoría) a un servicio en la nube. Es una decisión explícita del usuario y debe
  constar en el README.
- `ollama_client.py` queda como capa de compatibilidad (`LocalNarrativeGenerator`)
  para no romper los tests de ISSUE-04/05.
- `ClaudeCliProvider` depende de que `claude` esté en el PATH; si no, degrada al
  texto de respaldo sin romper el PDF.

## Verificación

- Tests por proveedor con `respx` (Ollama, Anthropic) y `subprocess.run` simulado
  (claude-cli): argumentos de lista, sin `shell`, fallback ante error, timeout y
  clave ausente.
- Tests de sanitización: los tres proveedores devuelven usernames, emails y
  porcentajes y la narrativa final no los contiene.
