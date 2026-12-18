# ISSUE-02 Plan: Ingesta GitHub + Git local + Detector de Bots

**Estado:** `Approved`
**Spec:** `.sdd/specs/ISSUE-02.md`
**Base:** ISSUE-01 cerrado (`48d4d4e`), 9 contratos Pydantic + `ConfigLoader` congelados.

---

## 1. Alcance exclusivo de ISSUE-02

Construir la capa de ingesta determinista y offline-first:

1. Normalización de URL y gestión de caché local (`cache/<owner>-<repo>`).
2. Clonado/actualización con `subprocess.run` en **lista de argumentos**.
3. Extracción de commits (sin merges) con autor, fecha UTC, archivos, tipo de
   cambio y líneas añadidas/eliminadas, excluyendo lockfiles, binarios,
   `node_modules/` y `.venv/`.
4. Detección de trailers `Co-Authored-By:` como metadatos.
5. Cliente GitHub (`httpx`) para PRs y eventos push, con token opcional,
   reintentos, rate-limit y degradación limpia.
6. Detector `is_ai_bot` basado **solo** en el autor primario y en el YAML.
7. Fachada `ingest_repository()` que devuelve `RepoIngestResult` ordenado.

**No incluye:** clasificación por categorías ni porcentajes (ISSUE-03), prompt
interactivo/nombres asignados (ISSUE-04), Ollama/PDF/entrypoint (ISSUE-05),
cambios en `models.py`/`config.py`, ni ninguna IA en la nube.

---

## 2. Archivos (5 de producción + 3 de test)

```text
src/repo_contrib/
├── ingest_models.py     # NUEVO: modelos internos + to_utc_iso + conversores ISSUE-01
├── bot_detector.py      # NUEVO: BotDetector sobre ConfigLoader
├── git_local.py         # NUEVO: URL/caché + GitLocalIngestor + errores tipados
├── github_api.py        # NUEVO: GitHubClient (httpx) + GitHubAPIError/RateLimit
└── ingest.py            # NUEVO: ingest_repository() fachada
tests/
├── test_git_local.py    # 21 tests
├── test_bot_detector.py # 9 tests
└── test_github_api.py   # 12 tests (respx)
```

Sin cambios en `pyproject.toml`, `config/categories_and_bots.yaml`,
`src/repo_contrib/models.py`, `src/repo_contrib/config.py` ni
`tests/conftest.py`. Las dependencias necesarias (`httpx`, `respx`, `pytest`)
ya están declaradas en ISSUE-01.

---

## 3. Contratos públicos a implementar

### 3.1 `src/repo_contrib/ingest_models.py`

```python
class ChangeType(str, Enum): ADD/MODIFY/DELETE

class EventSource(str, Enum): COMMIT/PULL_REQUEST/PUSH

def to_utc_iso(value: str) -> str

class AuthorIdentity(BaseModel):
    name: str; email: str | None = None; username: str | None = None
    @property match_key -> str

class FileChange(BaseModel):
    path: str; change_type: ChangeType
    added_lines: int = 0; removed_lines: int = 0; is_binary: bool = False
    @property changed_lines -> int

class IngestedEvent(BaseModel):
    source: EventSource; identifier: str; author: AuthorIdentity
    timestamp: str; message: str = ""
    files: list[FileChange]; co_authored_by: list[AuthorIdentity]
    number: int | None = None; merged_at: str | None = None
    is_ai_bot: bool = False; counts_towards_totals: bool = True
    @property added_lines/removed_lines/changed_files

class GitHubFetchResult(BaseModel):
    pull_requests: list[IngestedEvent]; push_events: list[IngestedEvent]
    available: bool = True; warnings: list[str]

class RepoIngestResult(BaseModel):
    repo_slug: str; repo_path: str; events: list[IngestedEvent]
    github_available: bool = True; warnings: list[str]
    @property human_events/bot_events/authors
    def to_commit_records() -> list[CommitRecord]
    def to_pull_request_records() -> list[PullRequestRecord]
```

Todos con `ConfigDict(extra="forbid")`. Validaciones: `files` con rutas únicas,
`PULL_REQUEST` exige `number` y `message`, `COMMIT`/`PUSH` prohíben `number`.

### 3.2 `src/repo_contrib/bot_detector.py`

```python
class BotDetector:
    def __init__(self, config: ConfigLoader) -> None
    @classmethod
    def from_yaml(cls, path: Path | str) -> "BotDetector"
    def is_ai_bot(self, author: AuthorIdentity) -> bool
    def annotate(self, event: IngestedEvent) -> IngestedEvent
    def annotate_all(self, events: Sequence[IngestedEvent]) -> list[IngestedEvent]
    def split(self, events: Sequence[IngestedEvent])
        -> tuple[list[IngestedEvent], list[IngestedEvent]]
```

Candidatos en orden: `username`, `name`, `email`, parte local del email.
`co_authored_by` nunca se evalúa. `annotate` usa `model_copy` (sin mutar).

### 3.3 `src/repo_contrib/git_local.py`

```python
DEFAULT_TIMEOUT_SECONDS = 300.0

class GitIngestError(RuntimeError)
class GitCommandError(GitIngestError)      # args, returncode, stderr
class GitTimeoutError(GitIngestError)      # args, timeout

def parse_github_url(url: str) -> str
def cache_dir_for(repo_slug: str, cache_root: Path) -> Path
def is_excluded_path(path: str) -> bool
def is_binary_path(path: str) -> bool
def parse_co_authored_by(message: str) -> list[AuthorIdentity]

class GitLocalIngestor:
    def __init__(self, repo_url, cache_root=Path("cache"), *,
                 timeout=DEFAULT_TIMEOUT_SECONDS, runner=None)
    @property repo_slug -> str
    @property repo_path -> Path          # absoluta
    def ensure_repo(self) -> Path
    def list_commit_shas(self, *, max_commits=None) -> list[str]
    def extract_events(self, *, max_commits=None) -> list[IngestedEvent]
```

Comandos exactos (siempre `list[str]`, `check=False`, `capture_output=True`,
`text=True`, `encoding="utf-8"`, `errors="replace"`, `timeout`):

```text
git clone --quiet <repo_url> <repo_path>
git -C <repo> fetch --prune --quiet origin
git -C <repo> symbolic-ref --quiet --short refs/remotes/origin/HEAD
git -C <repo> rev-parse --verify origin/main          # fallback
git -C <repo> rev-parse --verify origin/master        # fallback
git -C <repo> reset --hard --quiet <rama>
git -C <repo> -c core.quotepath=false log --no-merges --date=iso-strict \
    --format=%H%x1f%an%x1f%ae%x1f%aI%x1f%s%x1f%b%x1e [-n <max_commits>]
git -C <repo> -c core.quotepath=false diff-tree --no-commit-id -r --root \
    --no-renames --name-status <sha>
git -C <repo> -c core.quotepath=false diff-tree --no-commit-id -r --root \
    --no-renames --numstat <sha>
```

`runner` se resuelve en tiempo de llamada (`self._runner or subprocess.run`)
para permitir `monkeypatch.setattr("subprocess.run", fake)`.

### 3.4 `src/repo_contrib/github_api.py`

```python
GITHUB_API_BASE = "https://api.github.com"
GITHUB_API_VERSION = "2022-11-28"
DEFAULT_TIMEOUT_SECONDS = 10.0
DEFAULT_MAX_RETRIES = 3
DEFAULT_BACKOFF_SECONDS = 1.0
MAX_RETRY_AFTER_SECONDS = 60.0

class GitHubAPIError(RuntimeError)
class GitHubRateLimitError(GitHubAPIError)   # retry_after_seconds

class GitHubClient:
    def __init__(self, repo_slug, token=None, *, base_url=GITHUB_API_BASE,
                 timeout=10.0, max_retries=3, backoff_seconds=1.0,
                 max_pages=5, per_page=100, client=None, sleep=None)
    def close(self); def __enter__(self); def __exit__(self, *exc)
    def fetch_pull_requests(self) -> list[IngestedEvent]
    def fetch_push_events(self) -> list[IngestedEvent]
    def fetch_safe(self) -> GitHubFetchResult
```

Endpoints: `/repos/{slug}/pulls`, `/repos/{slug}/pulls/{number}/files`,
`/repos/{slug}/events`. Retries en `429`, `403` con `X-RateLimit-Remaining: 0`,
`5xx` y timeouts; sin retry en `401`/`404`/otros `4xx`. `sleep` inyectable.

### 3.5 `src/repo_contrib/ingest.py`

```python
DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "categories_and_bots.yaml"

def ingest_repository(
    repo_url: str, *, cache_root=Path("cache"), token=None, config_path=None,
    timeout=DEFAULT_TIMEOUT_SECONDS, max_commits=None, include_github=True,
    detector=None, ingestor=None, github_client=None,
) -> RepoIngestResult
```

Orden: parse URL → detector → ingestor → `ensure_repo` → `extract_events` →
`annotate_all` → `fetch_safe` (si aplica) → dedupe pushes por head SHA → orden
`(timestamp, source, identifier)`.

---

## 4. Flujo TDD (rojo → verde → refactor)

Cada paso: escribir primero los tests que fallan, luego la implementación mínima.

### Paso 1 — `ingest_models.py`

Tests: `test_repo_ingest_result_converts_to_issue01_commit_records`,
`test_repo_ingest_result_converts_to_issue01_pull_request_records`,
validaciones de `IngestedEvent` (rutas únicas, PR con `number`, commit sin
`number`), `to_utc_iso` con `Z`, `+02:00` y naive.

### Paso 2 — `git_local.py` (URL, caché y exclusiones)

Tests 1–6: `parse_github_url`, `cache_dir_for`, `is_excluded_path`,
`is_binary_path`.

### Paso 3 — `git_local.py` (clonado/actualización)

Tests 7–11: clonado, fetch+reset, lista de argumentos sin `shell=True`, ruta con
espacios, `GitCommandError` con stderr y `GitTimeoutError`.

### Paso 4 — `git_local.py` (extracción)

Tests 12–19: parseo del log con `\x1f`/`\x1e`, `--no-merges`, tipos de cambio,
exclusiones, `--root` en commit inicial, trailers `Co-Authored-By`,
`max_commits` y orden determinista.

### Paso 5 — `bot_detector.py`

Tests 22–27: patrones del YAML, humanos, commit humano con trailer de Claude,
YAML real del proyecto, no mutación/idempotencia y `split`.

### Paso 6 — `github_api.py`

Tests 31–42 con `respx`: mapeo de PRs y archivos, `PushEvent`, cabecera
`Authorization`, `429` + `Retry-After`, agotamiento de reintentos, `5xx`,
`404` sin retry, timeout, `fetch_safe` y paginación acotada.

### Paso 7 — `ingest.py`

Tests 28–30: degradación sin GitHub, dedupe de pushes y orden determinista,
inyectando `detector`, `ingestor` y `github_client` falsos.

### Paso 8 — Gate de calidad

```bash
python -m uv sync
python -m uv run --project . ruff check .
python -m uv run --project . pytest
```

Debe pasar también la suite de ISSUE-01 sin tocar `models.py`/`config.py`.

---

## 5. Lista de tests (42)

### `tests/test_git_local.py` (21)

1. `test_parse_github_url_accepts_https_with_git_suffix`
2. `test_parse_github_url_accepts_ssh_and_trailing_slash`
3. `test_parse_github_url_rejects_non_github_host`
4. `test_cache_dir_for_is_lowercase_and_slug_safe`
5. `test_is_excluded_path_matches_lockfiles_and_generated_dirs`
6. `test_is_binary_path_detects_images_archives_and_models`
7. `test_ensure_repo_clones_when_cache_is_missing`
8. `test_ensure_repo_fetches_and_resets_when_cache_exists`
9. `test_ensure_repo_passes_argument_list_and_never_shell_true`
10. `test_ensure_repo_raises_git_command_error_with_stderr`
11. `test_ensure_repo_raises_git_timeout_error`
12. `test_list_commit_shas_parses_record_separators_and_skips_merges`
13. `test_extract_events_parses_author_date_and_message`
14. `test_extract_events_maps_add_modify_delete_change_types`
15. `test_extract_events_filters_lockfiles_binaries_and_node_modules`
16. `test_extract_events_detects_co_authored_by_trailers`
17. `test_extract_events_supports_initial_commit_with_root_flag`
18. `test_extract_events_respects_max_commits`
19. `test_extract_events_orders_by_timestamp_and_identifier`
20. `test_repo_ingest_result_converts_to_issue01_commit_records`
21. `test_repo_ingest_result_converts_to_issue01_pull_request_records`

### `tests/test_bot_detector.py` (9)

22. `test_is_ai_bot_matches_yaml_patterns`
23. `test_is_ai_bot_is_false_for_human_authors`
24. `test_human_commit_with_claude_co_author_stays_human`
25. `test_bot_detector_loads_real_project_config`
26. `test_annotate_does_not_mutate_input_and_is_idempotent`
27. `test_split_separates_humans_and_bots`
28. `test_ingest_repository_degrades_when_github_is_unavailable`
29. `test_ingest_repository_deduplicates_push_events_by_head_sha`
30. `test_ingest_repository_orders_events_deterministically`

### `tests/test_github_api.py` (12)

31. `test_fetch_pull_requests_maps_fields_and_files`
32. `test_fetch_pull_requests_maps_file_status_to_change_type`
33. `test_fetch_pull_requests_applies_path_exclusions`
34. `test_fetch_push_events_filters_pushevents`
35. `test_client_sends_authorization_header_only_with_token`
36. `test_client_retries_on_429_and_honours_retry_after`
37. `test_client_raises_rate_limit_error_after_max_retries`
38. `test_client_retries_on_5xx_then_succeeds`
39. `test_client_raises_api_error_on_404_without_retry`
40. `test_client_raises_api_error_on_timeout_after_retries`
41. `test_fetch_safe_returns_warning_and_no_events_on_error`
42. `test_pagination_stops_on_short_page_and_respects_max_pages`

Infraestructura de test:

- `tmp_path` para cachés y rutas con espacios (`"cache dir"`, `"Repo Con Espacios"`).
- `monkeypatch.setattr("subprocess.run", fake)` devolviendo
  `subprocess.CompletedProcess(args, returncode, stdout, stderr)`.
- `respx.mock` para HTTP; `sleep=lambda _: None` para no esperar backoff.
- Sin red, sin `git` real, sin Ollama.

---

## 6. Trazabilidad requisito → implementación → test

| Requisito | Implementación | Tests |
|-----------|----------------|-------|
| Clonado/actualización con `subprocess.run` en lista, sin `shell=True`, Windows-safe | `git_local.GitLocalIngestor.ensure_repo/_run` | 7, 8, 9, 10, 11 |
| Commits sin merges, con autor/fecha/archivos/tipo/líneas | `git_local.extract_events` | 12–19 |
| Exclusión de lockfiles, binarios, `node_modules/`, `.venv/` | `is_excluded_path`, `is_binary_path` | 5, 6, 15 |
| `Co-Authored-By` detectado sin afectar la atribución | `parse_co_authored_by` + `co_authored_by` | 16, 24 |
| GitHub API con `httpx`, token opcional, retries/rate-limit/timeout, sin IA cloud | `github_api.GitHubClient` | 31–42 |
| Degradación limpia y `respx`-mockeable | `fetch_safe`, `client` inyectable | 41, 28 |
| `is_ai_bot` solo por autor primario | `bot_detector.BotDetector` | 22–25 |
| Compatibilidad con ISSUE-01 | `to_commit_records`, `to_pull_request_records` | 20, 21 |
| Determinismo y sin doble conteo | `to_utc_iso`, orden DEC-09, `counts_towards_totals` | 19, 29, 30 |

---

## 7. Criterios de aceptación (checklist)

- [ ] 5 archivos de producción creados; `models.py`/`config.py` intactos.
- [ ] `parse_github_url` soporta HTTPS/SSH y rechaza otros hosts.
- [ ] `ensure_repo` clona si falta y hace `fetch --prune` + `reset --hard` si existe.
- [ ] Ninguna invocación usa `shell=True`; todas pasan `list[str]` y `timeout`.
- [ ] Funciona con rutas que contienen espacios y mayúsculas (test dedicado).
- [ ] Merge commits, lockfiles, binarios, `node_modules/` y `.venv/` excluidos.
- [ ] Tipos `add`/`modify`/`delete` y conteos de líneas correctos.
- [ ] Commit humano con `Co-Authored-By: Claude` ⇒ `is_ai_bot=False` y 100 % humano.
- [ ] Bots del YAML (`dependabot[bot]`, `claude*`, `copilot*`, `*[bot]*`) detectados.
- [ ] `GitHubClient` con token opcional, timeout, retries, `Retry-After` y errores tipados.
- [ ] `fetch_safe` nunca lanza y la fachada conserva eventos locales.
- [ ] `respx` cubre PRs, archivos, pushes, 429, 5xx, 404 y timeout.
- [ ] Conversores a `CommitRecord`/`PullRequestRecord` validados.
- [ ] 42 tests nuevos en verde y los 18 de ISSUE-01 siguen en verde.
- [ ] `ruff check .` sin errores.
- [ ] Sin IA en la nube, sin LLM y sin cálculos de porcentajes en ISSUE-02.

---

## 8. Secuencia de commits sugerida (implementación futura)

1. `test(ingest): add failing models and URL/cache tests`
2. `feat(ingest): add internal ingest models`
3. `test(ingest): add failing git clone/log/diff tests`
4. `feat(ingest): add GitLocalIngestor with argument-list subprocess`
5. `test(ingest): add failing bot detector tests`
6. `feat(ingest): add BotDetector over YAML patterns`
7. `test(ingest): add failing GitHub API tests with respx`
8. `feat(ingest): add GitHubClient with retries and graceful degradation`
9. `feat(ingest): add ingest_repository facade`
10. `chore(ingest): satisfy ruff and pytest gate`

Cada commit debe mantener `pytest` y `ruff check .` en verde tras el paso de
implementación correspondiente.

---

## 9. Gotchas del entorno aplicables

- `uv` no está en PATH: usar `python -m uv run --project . <cmd>`.
- Python 3.12+ vía el venv del proyecto; no usar el Python 3.11 del sistema.
- Rutas con espacios: siempre lista de argumentos y `pathlib.Path`; nunca
  concatenar comandos.
- `core.autocrlf=true`: los conteos vienen de `--numstat`, sin conversiones extra.
- Git 2.49 en Windows: `--no-renames`, `--root` y `--date=iso-strict` están
  soportados.
- El servidor de Ollama no se usa en este issue.

---

## 10. Referencias

- `.sdd/specs/ISSUE-02.md`
- `.sdd/specs/ISSUE-01.md`, `.sdd/specs/ISSUE-01-plan.md`
- `.sdd/adr/ADR-001.md`, `.sdd/adr/ADR-002.md`, `.sdd/adr/ADR-003.md`
- `config/categories_and_bots.yaml`
- `src/repo_contrib/models.py`, `src/repo_contrib/config.py`

---

**Fin del plan ISSUE-02 — Estado: Aprobado**
