# ISSUE-02: Ingesta GitHub + Git local + Detector de Bots

**Estado:** `Approved`
**Fecha:** 2026-12-18
**Depende de:** ISSUE-01 (cerrado y aceptado)
**Bloquea a:** ISSUE-03 (clasificación y porcentajes), ISSUE-04 (nombres asignados), ISSUE-05 (Ollama/PDF/CLI)

---

## 1. Resumen

ISSUE-02 construye la **capa de ingesta** de la aplicación: clona o actualiza el
repositorio en una caché local, extrae commits y sus diffs con `git` invocado
mediante `subprocess.run` con **lista de argumentos** (nunca `shell=True`),
consulta la GitHub REST API con `httpx` para pull requests y eventos push, y
marca cada evento con `is_ai_bot` usando **exclusivamente el autor primario**
contra los patrones de `config/categories_and_bots.yaml` (ISSUE-01).

Toda la ingesta es **determinista y offline-first**: si la GitHub API no está
disponible (sin red, sin token, rate-limit, 404) la ingesta local continúa y el
resultado lo declara explícitamente. Ningún LLM participa en este issue.

---

## 2. Alcance

### 2.1 Incluido

1. Normalización y validación de URLs de GitHub (`https`, `ssh`, sufijo `.git`,
   barra final) y cálculo de la ruta de caché.
2. Clonado inicial y actualización (`fetch` + `reset --hard`) con `subprocess.run`
   en lista de argumentos, `pathlib.Path`, timeout configurable y errores claros.
3. Extracción de commits **excluyendo merge commits**, con autor (nombre, email,
   username cuando exista), fecha UTC, archivos tocados, tipo de cambio
   (`add`/`modify`/`delete`) y líneas añadidas/eliminadas.
4. Exclusión determinista de lockfiles, binarios, `node_modules/`, `.venv/` y
   directorios generados.
5. Detección de trailers `Co-Authored-By:` (se guardan como metadatos).
6. Cliente GitHub con `httpx`: token opcional (`--github-token` o `GITHUB_TOKEN`),
   timeout, reintentos con backoff exponencial y respeto de `Retry-After`,
   paginación acotada, degradación limpia y testabilidad con `respx`.
7. Detector de bots/IA basado en `ConfigLoader.is_bot()` de ISSUE-01.
8. Fachada `ingest_repository()` que compone los pasos anteriores y devuelve un
   `RepoIngestResult` ordenado y reproducible.
9. Conversión explícita a los contratos públicos de ISSUE-01
   (`CommitRecord`, `PullRequestRecord`) sin modificarlos.

### 2.2 Excluido (otros issues)

| Excluido | Issue |
|----------|-------|
| Clasificación por las 5 categorías técnicas y cálculo/redondeo de porcentajes | ISSUE-03 |
| Prompt interactivo, fusión de alias y nombres asignados | ISSUE-04 |
| Narrativa con Ollama, PDF con `fpdf2` y entrypoint `contrib` (`[project.scripts]`) | ISSUE-05 |
| Cambios en `src/repo_contrib/models.py` o `src/repo_contrib/config.py` | — (congelados por ISSUE-01) |
| Cualquier API de IA en la nube | Prohibido por AGENTS.md |

---

## 3. Decisiones de diseño

### DEC-01 — Archivos y granularidad

5 archivos de código de producción (límite 4–5) + 3 módulos de test:

```text
src/repo_contrib/
├── ingest_models.py     # Modelos internos de ingesta + conversión a ISSUE-01
├── bot_detector.py      # BotDetector (autor primario vs. YAML)
├── git_local.py         # URL/caché + GitLocalIngestor (subprocess en lista)
├── github_api.py        # GitHubClient (httpx + retries + degradación)
└── ingest.py            # ingest_repository() fachada determinista
tests/
├── test_git_local.py
├── test_bot_detector.py
└── test_github_api.py
```

### DEC-02 — Formato de `git log`

Una sola invocación con separadores de control, inmune a `|`, saltos de línea y
nombres con espacios:

```text
git -C <repo> -c core.quotepath=false log --no-merges --date=iso-strict \
    --format=%H%x1f%an%x1f%ae%x1f%aI%x1f%s%x1f%b%x1e [-n <max_commits>]
```

- `%x1f` = *unit separator* entre campos; `%x1e` = *record separator* entre commits.
- `--no-merges` excluye merge commits (requisito).
- `%aI` = fecha del autor en ISO-8601 estricto.
- `%b` = cuerpo del mensaje, necesario para los trailers `Co-Authored-By:`.

### DEC-03 — Diffs por commit

Dos invocaciones por commit, ambas deterministas y con `--no-renames`
(un rename se contabiliza como `delete` + `add`, sin heurísticas):

```text
git -C <repo> -c core.quotepath=false diff-tree --no-commit-id -r --root \
    --no-renames --name-status <sha>
git -C <repo> -c core.quotepath=false diff-tree --no-commit-id -r --root \
    --no-renames --numstat <sha>
```

- `--root` incluye el commit inicial (sin padre).
- `--name-status` aporta el tipo de cambio (`A`→`add`, `D`→`delete`, `M`/`T`→`modify`).
- `--numstat` aporta líneas añadidas/eliminadas; `-`/`-` indica binario.
- Las dos salidas se unen por ruta; una ruta ausente en `--numstat` cuenta 0/0.

### DEC-04 — Exclusiones deterministas

Se descarta un archivo (no genera `FileChange`) si cumple cualquiera:

1. Su *basename* (minúsculas) está en la lista de lockfiles o termina en `.lock`.
2. Alguna parte de la ruta está en los directorios excluidos.
3. `--numstat` lo reporta como binario (`-`/`-`) o su extensión está en la lista
   de binarios conocidos.

Esto resuelve la contradicción detectada con ISSUE-03: **la exclusión de
binarios prevalece**; las extensiones binarias que ISSUE-03 mapeaba a
`ml_ia_automatizaciones` (`.pth`, `.pt`, `.pkl`, …) no llegan a contar líneas y
esa categoría se nutre de fuentes de texto (`.ipynb`, `.py`, workflows, etc.).

### DEC-05 — `Co-Authored-By` no convierte un commit en bot

El trailer se **registra** en `IngestedEvent.co_authored_by`, pero:

- `is_ai_bot` se calcula **solo** con el autor primario.
- Las líneas del evento se atribuyen **100 % al autor primario**.
- `co_authored_by` nunca participa en el reparto de líneas ni en la exclusión de
  la Sección 2.

Por tanto, un commit de una persona con `Co-Authored-By: Claude
<noreply@anthropic.com>` cuenta 100 % para la persona (`is_ai_bot=False`).

### DEC-06 — Bot solo por autor primario

`BotDetector.is_ai_bot(author)` evalúa, en orden y con cortocircuito, los
candidatos no vacíos `username`, `name`, `email` y la parte local del email
contra `ConfigLoader.is_bot()`. No se inspeccionan mensajes, trailers ni
archivos. Un autor sin username usa `name` como `match_key` para agrupar.

### DEC-07 — `httpx.Client` síncrono con política de ADR-003

El flujo del CLI es secuencial y se ejecuta dentro de `typer`, por lo que se usa
`httpx.Client` síncrono. Se respeta la **política** de ADR-003 (timeouts,
reintentos con backoff exponencial, `Retry-After`, errores tipados) sin adoptar
`AsyncClient`; si ISSUE-05 necesita concurrencia, se revisará en su ADR. El
cliente se inyecta (`client: httpx.Client | None`) para que `respx` lo
intercepte y para tests sin red.

### DEC-08 — Sin doble conteo entre fuentes

- Los merge commits locales se excluyen (`--no-merges`), así que los PR no se
  duplican como commit local.
- Los eventos `push` de la API se descartan si su `identifier` (head SHA) ya
  existe como commit local.
- `IngestedEvent.counts_towards_totals` vale `True` solo para `COMMIT`. Los
  eventos `PULL_REQUEST` y `PUSH` aportan metadatos (título, archivos, autor)
  pero no líneas al total global; ISSUE-03 consume este flag.

### DEC-09 — Orden determinista

Todas las fechas se normalizan a UTC ISO-8601 (`+00:00`) con
`to_utc_iso()`; los eventos se ordenan por `(timestamp, source.value,
identifier)`. Mismo repositorio + misma configuración ⇒ mismo `RepoIngestResult`.

---

## 4. Contratos nuevos — `src/repo_contrib/ingest_models.py`

Modelos internos con `ConfigDict(extra="forbid")`. **No sustituyen** a los 9
modelos de ISSUE-01; conviven con ellos.

```python
class ChangeType(str, Enum):
    ADD = "add"
    MODIFY = "modify"
    DELETE = "delete"

class EventSource(str, Enum):
    COMMIT = "commit"
    PULL_REQUEST = "pull_request"
    PUSH = "push"

def to_utc_iso(value: str) -> str: ...

class AuthorIdentity(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1)
    email: str | None = None
    username: str | None = None

    @property
    def match_key(self) -> str: ...   # username → email → name, strip + casefold

class FileChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(min_length=1)
    change_type: ChangeType
    added_lines: int = Field(default=0, ge=0)
    removed_lines: int = Field(default=0, ge=0)
    is_binary: bool = False

    @property
    def changed_lines(self) -> int: ...   # added_lines + removed_lines

class IngestedEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: EventSource
    identifier: str = Field(min_length=1)      # sha de commit/push, sha de merge/head del PR
    author: AuthorIdentity
    timestamp: str = Field(min_length=1)       # UTC ISO-8601
    message: str = ""
    files: list[FileChange] = Field(default_factory=list)
    co_authored_by: list[AuthorIdentity] = Field(default_factory=list)
    number: int | None = Field(default=None, ge=1)   # nº de PR
    merged_at: str | None = None
    is_ai_bot: bool = False
    counts_towards_totals: bool = True

    # field_validator("files"): rutas únicas y no vacías
    # model_validator: PULL_REQUEST exige number y message; COMMIT/PUSH prohíben number

    @property
    def added_lines(self) -> int: ...
    @property
    def removed_lines(self) -> int: ...
    @property
    def changed_files(self) -> list[str]: ...  # orden de aparición, sin duplicados

class GitHubFetchResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pull_requests: list[IngestedEvent] = Field(default_factory=list)
    push_events: list[IngestedEvent] = Field(default_factory=list)
    available: bool = True
    warnings: list[str] = Field(default_factory=list)

class RepoIngestResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    repo_slug: str = Field(min_length=1)      # "owner/repo"
    repo_path: str = Field(min_length=1)      # ruta absoluta de la caché
    events: list[IngestedEvent] = Field(default_factory=list)
    github_available: bool = True
    warnings: list[str] = Field(default_factory=list)

    @property
    def human_events(self) -> list[IngestedEvent]: ...   # is_ai_bot is False
    @property
    def bot_events(self) -> list[IngestedEvent]: ...     # is_ai_bot is True
    @property
    def authors(self) -> list[AuthorIdentity]: ...       # primer visto, orden estable
    def to_commit_records(self) -> list[CommitRecord]: ...        # ISSUE-01
    def to_pull_request_records(self) -> list[PullRequestRecord]: ...  # ISSUE-01
```

`to_commit_records()` / `to_pull_request_records()` importan
`repo_contrib.models.CommitRecord` y `PullRequestRecord`:

- `CommitRecord(sha=identifier, timestamp=timestamp, changed_files=changed_files)`
  para eventos `source == COMMIT`.
- `PullRequestRecord(sha=identifier, title=message, merged_at=merged_at,
  changed_files=changed_files)` para eventos `source == PULL_REQUEST`.
- Incluyen eventos de bots: la separación de secciones es responsabilidad de
  ISSUE-03 (`is_ai_bot` viaja en el evento).

---

## 5. Git local — `src/repo_contrib/git_local.py`

```python
DEFAULT_TIMEOUT_SECONDS = 300.0

class GitIngestError(RuntimeError): ...
class GitCommandError(GitIngestError):
    def __init__(self, args: list[str], returncode: int, stderr: str) -> None: ...
class GitTimeoutError(GitIngestError):
    def __init__(self, args: list[str], timeout: float) -> None: ...

def parse_github_url(url: str) -> str: ...              # "owner/repo"
def cache_dir_for(repo_slug: str, cache_root: Path) -> Path: ...
def is_excluded_path(path: str) -> bool: ...
def is_binary_path(path: str) -> bool: ...
def parse_co_authored_by(message: str) -> list[AuthorIdentity]: ...

class GitLocalIngestor:
    def __init__(
        self,
        repo_url: str,
        cache_root: Path | str = Path("cache"),
        *,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        runner: Callable[..., Any] | None = None,   # None ⇒ subprocess.run en tiempo de llamada
    ) -> None: ...

    @property
    def repo_slug(self) -> str: ...
    @property
    def repo_path(self) -> Path: ...               # absoluta y resuelta

    def ensure_repo(self) -> Path: ...             # clone o fetch + reset --hard
    def list_commit_shas(self, *, max_commits: int | None = None) -> list[str]: ...
    def extract_events(self, *, max_commits: int | None = None) -> list[IngestedEvent]: ...
```

### 5.1 `parse_github_url`

Acepta `https://github.com/owner/repo(.git)(/)` y
`git@github.com:owner/repo(.git)`. Devuelve `"owner/repo"` sin `.git` y sin
barra final. Rechaza cualquier otro host con `ValueError` claro
(`"URL no válida para GitHub: <url>"`). No ejecuta red.

### 5.2 `cache_dir_for`

`cache_root / repo_slug.replace("/", "-").lower()`; crea el directorio con
`mkdir(parents=True, exist_ok=True)`. Nombres seguros en Windows y sin espacios
adicionales.

### 5.3 `ensure_repo` (clonado/actualización)

1. Si `repo_path / ".git"` no existe:
   `["git", "clone", "--quiet", repo_url, str(repo_path)]`
   (nótese: **sin `-C` antes de `clone`**, corrigiendo el borrador previo).
2. Si existe:
   `["git", "-C", str(repo_path), "fetch", "--prune", "--quiet", "origin"]`.
3. Rama por defecto, en orden determinista:
   `symbolic-ref --quiet --short refs/remotes/origin/HEAD` → si falla,
   `rev-parse --verify origin/main` → si falla, `origin/master`.
4. `["git", "-C", str(repo_path), "reset", "--hard", "--quiet", <rama>]`.

Si los tres pasos de resolución de rama fallan → `GitCommandError` con mensaje
que incluye la ruta y el comando. Devuelve `repo_path`.

### 5.4 `_run` (único punto de invocación de procesos)

```python
completed = runner(
    args,                     # list[str], nunca str, nunca shell=True
    capture_output=True,
    text=True,
    encoding="utf-8",
    errors="replace",
    timeout=self.timeout,
    check=False,
)
```

- `runner` se resuelve como `self._runner or subprocess.run` **en el momento de
  la llamada**, de modo que `monkeypatch.setattr("subprocess.run", fake)` en los
  tests tenga efecto.
- `returncode != 0` → `GitCommandError(args, returncode, stderr[:2000])`.
- `subprocess.TimeoutExpired` → `GitTimeoutError(args, timeout)`.
- `FileNotFoundError` → `GitIngestError("Git no está instalado o no está en PATH")`.
- Los mensajes no incluyen variables de entorno ni tokens.

### 5.5 `list_commit_shas` y `extract_events`

`list_commit_shas` usa DEC-02 y devuelve los SHA en el orden de `git log`
(descendente por fecha), sin duplicados. `extract_events` reutiliza la misma
salida, parsea los campos y, por commit, construye los `FileChange` con DEC-03 y
DEC-04. Los eventos se devuelven ordenados por DEC-09.

Parseo del log: se separa por `\x1e`, se ignoran registros vacíos y se exige
exactamente 6 campos por registro (`sha, nombre, email, fecha, asunto, cuerpo`).
Un registro malformado se ignora (no rompe la ingesta) y se documenta en
`warnings` del resultado de la fachada.

`parse_co_authored_by` reconoce líneas
`Co-Authored-By: Nombre <email>` (case-insensitive en la clave); si falta el
nombre usa la parte local del email. Nunca decide `is_ai_bot` (DEC-05).

---

## 6. Detector de bots — `src/repo_contrib/bot_detector.py`

```python
class BotDetector:
    def __init__(self, config: ConfigLoader) -> None: ...

    @classmethod
    def from_yaml(cls, path: Path | str) -> "BotDetector": ...

    def is_ai_bot(self, author: AuthorIdentity) -> bool: ...

    def annotate(self, event: IngestedEvent) -> IngestedEvent: ...   # copia, no muta
    def annotate_all(self, events: Sequence[IngestedEvent]) -> list[IngestedEvent]: ...
    def split(
        self, events: Sequence[IngestedEvent]
    ) -> tuple[list[IngestedEvent], list[IngestedEvent]]: ...          # (humanos, bots)
```

Reglas (DEC-05/DEC-06):

1. Candidatos en orden: `username`, `name`, `email`, parte local de `email`.
2. `is_ai_bot=True` **solo si** algún candidato coincide con un patrón activo de
   `config/categories_and_bots.yaml` (`dependabot[bot]`, `renovate[bot]`,
   `github-actions[bot]`, `claude*`, `copilot*`, `*copilot*`, `*[bot]*`, …).
3. `co_authored_by` se conserva pero **nunca** se evalúa.
4. `annotate` devuelve `event.model_copy(update={"is_ai_bot": ...})`; el evento de
   entrada no se muta (idempotencia verificable).
5. `from_yaml` usa `ConfigLoader.load_from_yaml`; sin YAML válido lanza la
   excepción de validación de ISSUE-01 (no se silencia).

---

## 7. GitHub API — `src/repo_contrib/github_api.py`

```python
GITHUB_API_BASE = "https://api.github.com"
GITHUB_API_VERSION = "2022-11-28"
DEFAULT_TIMEOUT_SECONDS = 10.0
DEFAULT_MAX_RETRIES = 3
DEFAULT_BACKOFF_SECONDS = 1.0
MAX_RETRY_AFTER_SECONDS = 60.0

class GitHubAPIError(RuntimeError): ...
class GitHubRateLimitError(GitHubAPIError):
    def __init__(self, message: str, retry_after_seconds: float | None = None) -> None: ...

class GitHubClient:
    def __init__(
        self,
        repo_slug: str,
        token: str | None = None,
        *,
        base_url: str = GITHUB_API_BASE,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        max_retries: int = DEFAULT_MAX_RETRIES,
        backoff_seconds: float = DEFAULT_BACKOFF_SECONDS,
        max_pages: int = 5,
        per_page: int = 100,
        client: httpx.Client | None = None,
        sleep: Callable[[float], None] | None = None,
    ) -> None: ...

    def close(self) -> None: ...
    def __enter__(self) -> "GitHubClient": ...
    def __exit__(self, *exc: object) -> None: ...

    def fetch_pull_requests(self) -> list[IngestedEvent]: ...
    def fetch_push_events(self) -> list[IngestedEvent]: ...
    def fetch_safe(self) -> GitHubFetchResult: ...      # nunca lanza
```

### 7.1 Configuración y cabeceras

- `repo_slug` validado con `^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$`; si no cumple,
  `ValueError`.
- Cabeceras: `Accept: application/vnd.github+json`,
  `X-GitHub-Api-Version: 2022-11-28` y
  `Authorization: Bearer <token>` **solo** si hay token.
- Token desde el argumento o, en la fachada, desde `GITHUB_TOKEN`. Nunca se
  escribe en logs, warnings ni mensajes de error.
- Sin ninguna API de IA; solo REST de GitHub.

### 7.2 Reintentos y rate-limit (política ADR-003)

Para `max_retries + 1` intentos:

- `200` → devolver respuesta.
- `429`, o `403` con `X-RateLimit-Remaining: 0` → `GitHubRateLimitError` tras
  agotar intentos; espera = `Retry-After` si existe (acotado a
  `MAX_RETRY_AFTER_SECONDS`) o `backoff_seconds * 2**intento`.
- `5xx` → backoff exponencial; al agotar → `GitHubAPIError`.
- `401` → `GitHubAPIError("token inválido o expirado")` sin reintento.
- `404` → `GitHubAPIError("repositorio no encontrado o privado sin token")` sin reintento.
- Otros `4xx` → `GitHubAPIError` con el código, sin reintento.
- `httpx.TimeoutException`/`httpx.TransportError` → reintento con backoff; al
  agotar → `GitHubAPIError("tiempo de espera agotado ...")`.
- `sleep` es inyectable (`Callable[[float], None]`, por defecto `time.sleep`)
  para que los tests no esperen.

### 7.3 Pull requests

- `GET /repos/{slug}/pulls?state=all&per_page=<n>&page=<p>`, hasta `max_pages`;
  se detiene cuando la página devuelve menos de `per_page` elementos.
- Por PR: `identifier = merge_commit_sha or head.sha`, `number = number`,
  `message = title`, `author = AuthorIdentity(name=user.login, username=user.login)`,
  `timestamp = merged_at or updated_at or created_at` normalizado,
  `merged_at` normalizado o `None`, `counts_towards_totals=False`.
- Archivos: `GET /repos/{slug}/pulls/{number}/files` (paginado, mismos límites).
  Mapeo de `status`: `added`→`add`, `removed`→`delete`,
  `modified`/`changed`/`renamed`→`modify`, desconocido→`modify`; se aplican las
  exclusiones de DEC-04 con `filename`, `additions`, `deletions`.
- Un fallo en la petición de archivos de un PR aborta `fetch_pull_requests`
  (el error se propaga a `fetch_safe`, que degrada el bloque GitHub completo).

### 7.4 Eventos push

- `GET /repos/{slug}/events?per_page=<n>&page=<p>`, filtrado por
  `type == "PushEvent"`.
- Por evento: `identifier = payload.head` (si falta, se omite),
  `author = AuthorIdentity(name=actor.login, username=actor.login)`,
  `timestamp = created_at`, `message = f"push a {payload.ref}"`, `files=[]`,
  `counts_towards_totals=False`.
- Limitación documentada: el endpoint `/events` solo expone eventos públicos
  recientes (≈90 días / 300 eventos). Es suficiente para ISSUE-02; una
  alternativa vía `/commits` queda fuera de alcance.

### 7.5 Degradación (`fetch_safe`)

```python
def fetch_safe(self) -> GitHubFetchResult:
    try:
        pull_requests = self.fetch_pull_requests()
        push_events = self.fetch_push_events()
        return GitHubFetchResult(pull_requests=pull_requests,
                                 push_events=push_events, available=True)
    except (GitHubAPIError, httpx.HTTPError) as exc:
        return GitHubFetchResult(
            available=False,
            warnings=[f"GitHub API no disponible: {exc}. Se continúa con datos locales."],
        )
```

Nunca lanza y nunca incluye el token en el mensaje. La fachada conserva los
eventos locales y propaga `available` a `RepoIngestResult.github_available`.

---

## 8. Fachada — `src/repo_contrib/ingest.py`

```python
DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "categories_and_bots.yaml"

def ingest_repository(
    repo_url: str,
    *,
    cache_root: Path | str = Path("cache"),
    token: str | None = None,
    config_path: Path | str | None = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    max_commits: int | None = None,
    include_github: bool = True,
    detector: BotDetector | None = None,
    ingestor: GitLocalIngestor | None = None,
    github_client: GitHubClient | None = None,
) -> RepoIngestResult: ...
```

Pasos deterministas:

1. `repo_slug = parse_github_url(repo_url)`.
2. `detector = detector or BotDetector.from_yaml(config_path or DEFAULT_CONFIG_PATH)`.
3. `ingestor = ingestor or GitLocalIngestor(repo_url, cache_root, timeout=timeout)`.
4. `repo_path = ingestor.ensure_repo()`.
5. `events = detector.annotate_all(ingestor.extract_events(max_commits=max_commits))`.
6. Si `include_github`:
   - `client = github_client or GitHubClient(repo_slug, token=token or os.environ.get("GITHUB_TOKEN"))`;
   - `outcome = client.fetch_safe()`;
   - se añaden `outcome.pull_requests`;
   - los `push_events` se añaden solo si su `identifier` no está ya entre los SHA
     de commits locales (DEC-08);
   - `github_available = outcome.available`; `warnings += outcome.warnings`.
7. Ordenar por `(timestamp, source.value, identifier)` y devolver
   `RepoIngestResult(repo_slug=..., repo_path=str(repo_path), ...)`.

Los parámetros inyectables (`detector`, `ingestor`, `github_client`) existen para
tests sin red y sin `git` real. Los errores de Git (`GitIngestError`) **sí** se
propagan: sin repositorio local no hay análisis posible.

---

## 9. Compatibilidad con ISSUE-01

- `src/repo_contrib/models.py` y `src/repo_contrib/config.py` **no se modifican**.
- Los 9 contratos siguen siendo la API pública; ISSUE-02 solo añade modelos
  internos en `ingest_models.py` y expone conversores explícitos.
- `ConfigLoader.is_bot()` y `BotConfig.matches()` son la única fuente de verdad
  de bots; no se duplican patrones en código.
- No se introduce ningún campo obligatorio nuevo en los modelos existentes, por
  lo que los tests de ISSUE-01 deben seguir pasando sin cambios.

---

## 10. Tests TDD (rojo → verde)

Comando de calidad:

```bash
python -m uv run --project . pytest
python -m uv run --project . ruff check .
```

### `tests/test_git_local.py`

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

### `tests/test_bot_detector.py`

22. `test_is_ai_bot_matches_yaml_patterns`
23. `test_is_ai_bot_is_false_for_human_authors`
24. `test_human_commit_with_claude_co_author_stays_human`
25. `test_bot_detector_loads_real_project_config`
26. `test_annotate_does_not_mutate_input_and_is_idempotent`
27. `test_split_separates_humans_and_bots`
28. `test_ingest_repository_degrades_when_github_is_unavailable`
29. `test_ingest_repository_deduplicates_push_events_by_head_sha`
30. `test_ingest_repository_orders_events_deterministically`

### `tests/test_github_api.py` (respx)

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

Los tests de Git usan `tmp_path` y `monkeypatch.setattr("subprocess.run", fake)`
con `subprocess.CompletedProcess` sintéticos; ningún test toca la red ni clona
repositorios reales. Los tests de GitHub usan `respx.mock` y un `sleep` falso.

---

## 11. Criterios de aceptación

- [ ] `parse_github_url` acepta HTTPS/SSH con y sin `.git` y rechaza otros hosts.
- [ ] `ensure_repo` clona si falta y actualiza con `fetch` + `reset --hard` si existe.
- [ ] Todas las llamadas a Git usan `subprocess.run` con `list[str]`, sin
      `shell=True`, con `timeout`, `encoding="utf-8"` y errores claros.
- [ ] Rutas con espacios y mayúsculas funcionan (test con `tmp_path` que las contiene).
- [ ] Se excluyen merge commits, lockfiles, binarios, `node_modules/` y `.venv/`.
- [ ] Cada evento lleva autor (nombre/email/username), fecha UTC, archivos
      tocados, tipo de cambio y líneas añadidas/eliminadas.
- [ ] Los trailers `Co-Authored-By:` se registran y **no** convierten el commit en bot.
- [ ] `is_ai_bot=True` solo cuando el autor primario coincide con el YAML.
- [ ] `GitHubClient` usa `httpx`, token opcional, timeout, reintentos con backoff,
      `Retry-After` y errores tipados; es mockeable con `respx`.
- [ ] `fetch_safe` degrada sin excepción y la fachada conserva los datos locales.
- [ ] `RepoIngestResult.to_commit_records()` y `to_pull_request_records()`
      producen contratos válidos de ISSUE-01.
- [ ] Los 18 tests de ISSUE-01 siguen pasando sin modificar `models.py`/`config.py`.
- [ ] `python -m uv run --project . pytest` en verde.
- [ ] `python -m uv run --project . ruff check .` sin errores (line-length 100, E/F/I/N).
- [ ] Máximo 5 archivos de código de producción.

---

## 12. Riesgos y límites conocidos

1. **Rendimiento**: dos invocaciones `git diff-tree` por commit. Con `max_commits`
   acotado y caché local es aceptable; una extracción masiva con
   `git log --numstat` queda como optimización futura.
2. **Endpoint `/events`**: solo eventos públicos recientes; los pushes históricos
   no se recuperan por API.
3. **Falsos positivos de bot**: el patrón `claude*` también marcaría a una persona
   llamada "Claude …". Es el comportamiento determinista acordado en ISSUE-01 y
   se corrige editando el YAML, no el código.
4. **Renames**: con `--no-renames` cuentan como `delete` + `add`; las líneas no se
   pierden, pero el tipo de cambio es más granular.
5. **`core.autocrlf=true`**: los conteos de líneas vienen de `--numstat` (Git
   normaliza), por lo que no se requieren conversiones adicionales.

---

## 13. Referencias

- `.sdd/prd.md` — fases 1 y 2 (ingesta y detección de bots).
- `.sdd/specs/ISSUE-01.md`, `.sdd/specs/ISSUE-01-review.md` — contratos cerrados.
- `.sdd/specs/ISSUE-02-plan.md` — plan de implementación y tests.
- `.sdd/specs/ISSUE-02-review.md` — revisión aprobada.
- `.sdd/adr/ADR-001.md` — contratos Pydantic y detección determinista de bots.
- `.sdd/adr/ADR-002.md` — `subprocess` con lista de argumentos, nunca `shell=True`.
- `.sdd/adr/ADR-003.md` — timeouts, reintentos y rate-limit con `httpx`.
- `config/categories_and_bots.yaml` — única fuente de patrones de bots.

---

**Fin de la especificación ISSUE-02 — Estado: Approved**
