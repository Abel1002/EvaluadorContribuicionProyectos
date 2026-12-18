# ISSUE-02 Review: Ingesta GitHub + Git local + Detector de Bots — Aprobado

**Estado:** `Approved`
**Fecha de Revisión:** 2026-12-18
**Autor de la Revisión:** Sistema + Usuario
**Base:** ISSUE-01 cerrado y aceptado (commit `48d4d4e`)

---

## Resumen Ejecutivo

Este documento consolida el alcance final aprobado de ISSUE-02: la capa de
ingesta que clona/actualiza el repositorio en caché local, extrae commits con sus
diffs mediante `subprocess.run` con lista de argumentos, consulta la GitHub REST
API con `httpx` para pull requests y eventos push, y marca cada evento con
`is_ai_bot` según los patrones de `config/categories_and_bots.yaml`.

**ISSUE-02 EXCLUYE:** clasificación por categorías y porcentajes (ISSUE-03),
prompt interactivo y nombres asignados (ISSUE-04), narrativa Ollama, PDF y
entrypoint CLI (ISSUE-05). Tampoco modifica los 9 contratos de ISSUE-01 ni el
cargador YAML.

Regla central aprobada: **`is_ai_bot=True` solo si el autor primario coincide con
los patrones de bots/IA**. Un commit de una persona con
`Co-Authored-By: Claude <noreply@anthropic.com>` cuenta **100 % para la persona**;
el trailer se registra como metadato y nunca se usa para excluir ni repartir.

---

## 1. Objetivo Aprobado

1. Normalizar URLs de GitHub y gestionar la caché `cache/<owner>-<repo>`.
2. Clonar si falta y actualizar con `fetch --prune` + `reset --hard` si existe.
3. Extraer commits excluyendo merges, con autor, fecha UTC, archivos tocados,
   tipo de cambio (`add`/`modify`/`delete`) y líneas añadidas/eliminadas.
4. Excluir lockfiles, binarios, `node_modules/`, `.venv/` y directorios generados.
5. Detectar trailers `Co-Authored-By:` sin alterar la atribución.
6. Consultar PRs y eventos push con `httpx`, token opcional, reintentos,
   rate-limit, timeout y degradación limpia.
7. Detectar bots/IA por autor primario usando el YAML de ISSUE-01.
8. Componer todo en `ingest_repository()` devolviendo un `RepoIngestResult`
   determinista y compatible con los contratos de ISSUE-01.

---

## 2. Artefactos Aprobados

### 2.1 Archivos (5 de producción + 3 de test)

```text
src/repo_contrib/
├── ingest_models.py     # Modelos internos + to_utc_iso + conversores ISSUE-01
├── bot_detector.py      # BotDetector sobre ConfigLoader
├── git_local.py         # URL/caché + GitLocalIngestor + errores tipados
├── github_api.py        # GitHubClient (httpx) + errores tipados
└── ingest.py            # ingest_repository() fachada
tests/
├── test_git_local.py    # 21 tests
├── test_bot_detector.py # 9 tests
└── test_github_api.py   # 12 tests con respx
```

Sin cambios en `pyproject.toml`, `config/categories_and_bots.yaml`,
`src/repo_contrib/models.py`, `src/repo_contrib/config.py` ni `tests/conftest.py`.

### 2.2 Modelos internos (`ingest_models.py`)

Todos con `ConfigDict(extra="forbid")`:

| Modelo | Campos y reglas |
|--------|-----------------|
| `ChangeType(str, Enum)` | `add`, `modify`, `delete` |
| `EventSource(str, Enum)` | `commit`, `pull_request`, `push` |
| `AuthorIdentity` | `name` (min 1), `email`, `username`; `match_key` = username → email → name normalizado |
| `FileChange` | `path` (min 1), `change_type`, `added_lines >= 0`, `removed_lines >= 0`, `is_binary`; `changed_lines` |
| `IngestedEvent` | `source`, `identifier`, `author`, `timestamp` (UTC ISO-8601), `message`, `files` (rutas únicas), `co_authored_by`, `number` (PR), `merged_at`, `is_ai_bot`, `counts_towards_totals` |
| `GitHubFetchResult` | `pull_requests`, `push_events`, `available`, `warnings` |
| `RepoIngestResult` | `repo_slug`, `repo_path`, `events`, `github_available`, `warnings`; `human_events`, `bot_events`, `authors`, `to_commit_records()`, `to_pull_request_records()` |

`to_commit_records()` y `to_pull_request_records()` producen `CommitRecord` y
`PullRequestRecord` de ISSUE-01 sin modificarlos, e incluyen eventos de bots
(la separación de secciones corresponde a ISSUE-03).

### 2.3 Git local (`git_local.py`)

- `parse_github_url()` acepta HTTPS/SSH con o sin `.git` y barra final; rechaza
  otros hosts con `ValueError`.
- `cache_dir_for()` usa `cache/<owner>-<repo>` en minúsculas.
- `GitLocalIngestor.ensure_repo()`: `git clone` (sin `-C` previo) o
  `fetch --prune` + resolución determinista de rama (`origin/HEAD` →
  `origin/main` → `origin/master`) + `reset --hard`.
- `_run()` es el único punto de invocación: `list[str]`, `capture_output`,
  `text=True`, `encoding="utf-8"`, `errors="replace"`, `timeout`, `check=False`;
  **nunca `shell=True`**. `runner` se resuelve en tiempo de llamada para que
  `monkeypatch.setattr("subprocess.run", fake)` funcione.
- Errores: `GitCommandError(args, returncode, stderr)`, `GitTimeoutError(args, timeout)`
  y `GitIngestError` si Git no está instalado.
- `git log` con `--no-merges`, `--date=iso-strict` y separadores `\x1f`/`\x1e`.
- Diffs con `diff-tree --no-commit-id -r --root --no-renames --name-status` y
  `--numstat`; `-`/`-` ⇒ binario.
- Exclusiones: lockfiles (incluido cualquier `*.lock`), `node_modules/`,
  `.venv/`, `venv/`, `dist/`, `build/`, `__pycache__/`, `.git/`, cachés de
  herramientas y extensiones binarias conocidas.
- `parse_co_authored_by()` extrae `Co-Authored-By: Nombre <email>` sin decidir
  `is_ai_bot`.

### 2.4 Detector de bots (`bot_detector.py`)

- `BotDetector(config)`, `from_yaml(path)`, `is_ai_bot(author)`, `annotate(event)`,
  `annotate_all(events)`, `split(events)`.
- Candidatos en orden: `username`, `name`, `email`, parte local del email;
  coincidencia vía `ConfigLoader.is_bot()` (patrones del YAML, `*` y `[bot]`).
- `co_authored_by` nunca se evalúa (regla del commit humano con Claude).
- `annotate` usa `model_copy` (no muta la entrada) y es idempotente.

### 2.5 GitHub API (`github_api.py`)

- `GitHubClient(repo_slug, token=None, ...)` con `httpx.Client`, base
  `https://api.github.com`, `X-GitHub-Api-Version: 2022-11-28` y
  `Authorization: Bearer` solo si hay token.
- PRs: `/repos/{slug}/pulls?state=all` + `/repos/{slug}/pulls/{number}/files`,
  paginación acotada por `max_pages`/`per_page`, mapeo de `status` a `ChangeType`
  y mismas exclusiones de rutas.
- Pushes: `/repos/{slug}/events` filtrado por `type == "PushEvent"`; sin archivos
  y sin contribuir a totales.
- Reintentos con backoff exponencial en `429`, `403` con
  `X-RateLimit-Remaining: 0`, `5xx` y timeouts; respeta `Retry-After` (máx. 60 s).
  `401`/`404`/otros `4xx` fallan sin reintento con mensaje claro.
- `GitHubRateLimitError` y `GitHubAPIError` tipados; `sleep` inyectable.
- `fetch_safe()` nunca lanza: devuelve `GitHubFetchResult(available=False,
  warnings=[...])` y permite seguir con datos locales.
- `client` inyectable y transporte `httpx` ⇒ `respx`-mockeable; ninguna IA en la
  nube.

### 2.6 Fachada (`ingest.py`)

`ingest_repository(repo_url, *, cache_root, token, config_path, timeout,
max_commits, include_github, detector, ingestor, github_client)`:

1. `parse_github_url` → `repo_slug`.
2. `BotDetector.from_yaml` (YAML real del proyecto por defecto).
3. `GitLocalIngestor.ensure_repo()` + `extract_events()`.
4. `annotate_all()`.
5. `GitHubClient.fetch_safe()` si `include_github`; dedupe de pushes cuyo head
   SHA ya existe como commit local.
6. Orden `(timestamp, source, identifier)` y `RepoIngestResult`.

Los errores de Git se propagan (sin repo local no hay análisis); los de GitHub
degradan con warning.

---

## 3. Reglas Deterministas Aprobadas

1. **Formato Git**: `%H%x1f%an%x1f%ae%x1f%aI%x1f%s%x1f%b%x1e` con `--no-merges`.
2. **Diffs**: `--name-status` + `--numstat` con `--root` y `--no-renames`
   (rename = `delete` + `add`).
3. **Exclusiones**: lockfiles/`*.lock`, directorios generados, binarios por
   `--numstat` o extensión. La exclusión de binarios prevalece sobre el mapeo de
   ISSUE-03 para `.pth`/`.pt`/`.pkl`.
4. **Bots**: solo autor primario; `co_authored_by` es metadato.
5. **Fechas**: normalizadas a UTC ISO-8601 (`to_utc_iso`), orden lexicográfico
   estable.
6. **Sin doble conteo**: merge commits excluidos; pushes deduplicados por head
   SHA; `counts_towards_totals=True` solo para `COMMIT`.

---

## 4. Flujo TDD Aprobado

1. Escribir tests failing por módulo (modelos → URL/caché → clone → extracción →
   bots → GitHub → fachada).
2. Implementación mínima que los haga pasar.
3. Gate:

```bash
python -m uv sync
python -m uv run --project . ruff check .
python -m uv run --project . pytest
```

4. Mantener ≤5 archivos de producción y no tocar `models.py`/`config.py`.

### Tests aprobados (42)

`tests/test_git_local.py` (21): parseo de URL (HTTPS/SSH/rechazo), caché,
exclusiones (lockfiles/dirs/binarios), clonado, fetch+reset, lista de argumentos
sin `shell=True`, ruta con espacios, `GitCommandError`, `GitTimeoutError`,
parseo del log, tipos de cambio, filtros, `Co-Authored-By`, commit inicial,
`max_commits`, orden y conversores a ISSUE-01.

`tests/test_bot_detector.py` (9): patrones del YAML, humanos, commit humano con
trailer de Claude, YAML real, no mutación/idempotencia, `split`, degradación sin
GitHub, dedupe de pushes y orden determinista.

`tests/test_github_api.py` (12): mapeo de PRs/archivos, `PushEvent`,
`Authorization` condicional, `429` + `Retry-After`, agotamiento de reintentos,
`5xx`, `404` sin retry, timeout, `fetch_safe` y paginación.

Infraestructura: `tmp_path`, `monkeypatch.setattr("subprocess.run", fake)`,
`respx.mock`, `sleep` falso; sin red, sin `git` real, sin Ollama.

---

## 5. Exclusiones Claras (ISSUE-02 Only)

**No implementa en ISSUE-02:**

- Clasificación de archivos en las 5 categorías y cálculo/redondeo de
  porcentajes — ISSUE-03.
- Prompt interactivo, fusión de alias y nombres asignados — ISSUE-04.
- Narrativa con Ollama, PDF con `fpdf2`, entrypoint `contrib` y
  `[project.scripts]` — ISSUE-05.
- Cambios en los contratos públicos (`models.py`) o en el cargador YAML
  (`config.py`) — congelados por ISSUE-01.
- Cualquier API de IA en la nube.

---

## 6. Checklist de Revisión (Aprobado)

- [x] Clonado/actualización con `subprocess.run` en lista de argumentos, nunca
      `shell=True`, con `timeout`, `pathlib.Path` y errores claros.
- [x] Compatible con Windows y rutas con espacios (test dedicado con `tmp_path`).
- [x] Commits sin merges con autor, fecha UTC, archivos, tipo de cambio y líneas.
- [x] Exclusión de lockfiles, binarios, `node_modules/` y `.venv/`.
- [x] `Co-Authored-By:` registrado; commit humano con Claude sigue 100 % humano.
- [x] `is_ai_bot=True` solo por autor primario contra el YAML.
- [x] GitHub API con `httpx`, token opcional, reintentos, rate-limit y timeout.
- [x] Degradación limpia cuando la API no está disponible.
- [x] `respx`-mockeable mediante `client` inyectable.
- [x] Contratos de ISSUE-01 intactos y conversores explícitos.
- [x] Máximo 5 archivos de código de producción.
- [x] TDD rojo → verde y gate `pytest` + `ruff check .` definido.
- [x] Sin IA en la nube y sin LLM en este issue.

---

## 7. Próximos Pasos Tras Aprobación

1. Implementar ISSUE-02 con TDD estricto (42 tests) y los 5 módulos aprobados.
2. ISSUE-03: clasificador de categorías y motor de porcentajes con redondeo a 2
   decimales, consumiendo `is_ai_bot` y `counts_towards_totals`.
3. ISSUE-04: normalización de nombres y prompt interactivo sobre
   `RepoIngestResult.authors`.
4. ISSUE-05: narrativa Ollama, PDF `fpdf2` y entrypoint `contrib`.

---

## 8. Referencias

- `.sdd/specs/ISSUE-02.md` — especificación aprobada.
- `.sdd/specs/ISSUE-02-plan.md` — plan, contratos y tests.
- `.sdd/prd.md` — fases 1 y 2 del producto.
- `.sdd/specs/ISSUE-01.md`, `.sdd/specs/ISSUE-01-review.md` — contratos cerrados.
- `.sdd/adr/ADR-001.md` — contratos Pydantic y detección determinista de bots.
- `.sdd/adr/ADR-002.md` — `subprocess` con lista de argumentos.
- `.sdd/adr/ADR-003.md` — timeouts, reintentos y rate-limit con `httpx`.
- `config/categories_and_bots.yaml` — única fuente de patrones de bots.

---

**Fin del documento de revisión — Estado: Approved**
