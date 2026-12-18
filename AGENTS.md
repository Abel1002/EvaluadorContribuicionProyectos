# Contribución — repo-contrib-pdf

Constitución de desarrollo de esta aplicación. Las reglas de las secciones **SDD** son
obligatorias y estrictas: no hay código de producción sin Spec aprobada.

## 0. Estado del repositorio

- Repositorio **verde** (sin commits). No hay historia que heredar ni README previo.
- `opencode.json` está vacío: esta AGENTS.md es la única fuente de instrucciones.
- Si la arquitectura no está clara, pregúntate primero qué hace el entrypoint y cómo
  se encadena con `subprocess`/`httpx`, no leaf files.

## 1. Propósito de la aplicación

CLI interactiva 100% local (Windows/Linux/macOS) que:

1. Recibe una o varias URLs de repositorios de GitHub.
2. Clona cada repo y extrae commits, PRs y eventos push.
3. Para cada evento extraído, **atribuye** el trabajo al autor del commit/PR
   (`git log --format` / `git reflog` / `gh pr view` o el equivalente en el
   clone local) y guarda, por evento, su autor, su fecha, los archivos
   tocados y el tipo de cambio (`add`, `modify`, `delete`).
4. Agrupa los eventos por autor y calcula el tamaño de cada cambio (bytes o
   líneas, según se decida en la Spec) para obtener los porcentajes.
5. Calcula de forma **determinista**:
   - **Sección 1:** porcentaje total del proyecto realizado por cada contribuidor.
   - **Sección 2:** porcentaje de cada una de las 5 categorías técnicas por
     contribuidor humano: `frontend`, `backend`,
     `conexiones_api_servidores`, `limpieza_datos`,
     `ml_ia_automatizaciones` (excluyendo estrictamente bots/IA: Claude, Copilot,
     Dependabot, etc.).
6. Tras analizar 1 repositorio, pregunta interactivamente el **nombre real asignado**
   de cada contribuidor (permitiendo fusionar varios aliases) y el **nombre del grupo**.
   Flujo:
   1. Para cada autor humano detectado, mostrar su `username`/`email` y pedir el
      nombre real asignado. Si el mismo nombre aparece con varios aliases, se
      fusionan en una sola entrada.
   2. Pedir el nombre del grupo (una sola vez).
   3. Si la lista de personas es grande, se puede responder `batch` para pedir
      todos los nombres de una vez; el alias se fusiona igual.
7. Redacta con IA local qué ha hecho cada persona usando **solo** su nombre asignado,
   y genera el informe en **PDF** con:
   - Título: `Análisis contribución de trabajo (<nombre del grupo>)`
   - Subtítulo: `(<nombres asignados de los contribuidores>)`

## 2. Stack tecnológico fijo

- Python 3.12+ gestionado con `uv` y `pyproject.toml`.
- Contratos y validación: `pydantic>=2.0`.
- HTTP/APIs (GitHub y Ollama): `httpx` con manejo de rate-limit y reintentos.
- Git local: `subprocess` con argumentos en lista (`["git", ...]`), **nunca
  `shell=True`** (rutas de Windows).
- CLI interactiva: `typer` + `rich` (tablas claras y prompts interactivos).
- Generación de PDF: `fpdf2` (puro, UTF-8 en Windows sin dependencias nativas).
- Configuración editable de categorías y bots: `pyyaml`.
- Testing/calidad: `pytest`, `respx`, `ruff`.

## 3. Reglas de IA (proveedor LLM configurable; RTX 5070, 12 GB VRAM)

- **Proveedor por defecto: `ollama`** (local, `http://localhost:11434`, modelo por
  defecto `qwen3.5:9b`, configurable con `--model`).
- Proveedores opcionales, **solo** si el usuario los elige explícitamente
  (`--provider` o `llm.provider` en `config/categories_and_bots.yaml`):
  - `claude-cli`: ejecuta `claude -p --model <modelo>` con `subprocess` (lista de
    argumentos, nunca `shell=True`) usando la suscripción local de Claude Code.
    Modelo por defecto `sonnet` (`llm.claude_model`).
  - `anthropic`: API HTTP `https://api.anthropic.com/v1/messages` con
    `ANTHROPIC_API_KEY` leída del entorno. Modelo por defecto `claude-sonnet-5-5`
    (`llm.anthropic_model`).
- `claude-cli` y `anthropic` son inferencia en la nube: **nunca** se activan por
  defecto, **nunca** son fallback automático de Ollama y no existe ninguna otra API
  de IA en la nube. Si un proveedor falla (no instalado, timeout, sin clave, HTTP
  de error), la narrativa degrada a texto de respaldo y el PDF se genera igualmente.
- Todos los conteos y porcentajes son **100% deterministas en Python**. Ningún
  proveedor calcula porcentajes.
- Los tres proveedores implementan la misma interfaz y pasan por el mismo flujo:
  el prompt se sanea **antes** de enviarse (sin usernames, emails, alias crudos ni
  porcentajes) y la respuesta se sanea **después** con el mismo sanitizador
  determinista.
- El análisis cualitativo y todo el contenido del PDF usan SIEMPRE los **nombres
  asignados** y nunca usernames/emails crudos de GitHub/Git.

## 4. Reglas SDD obligatorias

- Ningún código de producción sin Spec aprobada en `.sdd/specs/`.
- Decisiones técnicas clave documentadas en `.sdd/adr/`.
- **TDD estricto:** primero tests que fallen, luego implementación mínima que los pase,
  y verificar `pytest` + `ruff check .`.
- Granularidad atómica: máximo **4–5 archivos de código por issue**.

## 5. Gotchas verificados del entorno (Windows)

- **`uv` no está en PATH.** Se instala con `python -m pip install uv` y luego se llama
  como `python -m uv` (el paquete `uv` es puro Python). No escribas `uv ...` solo.
- Python del sistema es **3.11**, pero el proyecto exige **3.12+**:
  `python -m uv venv --python 3.12 <ruta>` → `python -m uv run --project <ruta> <cmd>`.
- `respx` no venía instalado: las dependencias se instalan desde `pyproject.toml` con
  `python -m uv sync` (red disponible, PyPI alcanzable).
- El CLI de Ollama está instalado pero el **servidor no** corre: arranca `ollama serve`
  y verifica `ollama list` antes de generar; el modelo puede requerir `ollama pull`.
- Git 2.49.0 en Windows; `core.autocrlf=true` a nivel de repo.
- Rutas con espacios: siempre `subprocess` con lista de argumentos y ruta absoluta.
- Con el `.venv` del proyecto activo, `python` apunta a un venv **sin pip ni uv**. Usa
  el `uv.exe` del Python 3.13 del sistema (`<Python313>\Scripts\uv.exe`) o un shell sin
  el venv activo.
- `claude` nativo instalado en `%USERPROFILE%\.local\bin\claude.exe`; se invoca como
  `["claude", ...]` sin `shell=True` (verificado con `where.exe claude`).
- No hay `README` ni scripts de tarea: si faltan, el orden es
  `ruff check .` → `pytest` → `python -m uv run --project .`.

## 6. Flujo de trabajo

1. Leer esta AGENTS.md y `opencode.json`.
2. Escribir/actualizar la Spec en `.sdd/specs/` (ADR en `.sdd/adr/` para decisiones clave).
3. `python -m uv sync` → `python -m uv run --project . ruff check .` → `pytest`.
4. Para cada issue: ≤4–5 archivos. Tests primero (deben fallar), luego código mínimo.