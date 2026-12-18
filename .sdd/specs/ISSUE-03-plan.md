# ISSUE-03 Plan: Clasificador de 5 Categorías + Motor Determinista de Porcentajes

**Estado:** `Approved`
**Spec base:** `.sdd/specs/ISSUE-03.md` (prevalecen las reglas finales de este plan)
**Depende de:** ISSUE-01 (contratos) e ISSUE-02 (`IngestedEvent`)

---

## 1. Alcance

1. Clasificador determinista de rutas en las 5 categorías exactas:
   `frontend`, `backend`, `conexiones_api_servidores`, `limpieza_datos`,
   `ml_ia_automatizaciones`.
2. Archivos fuera de las 5 categorías (README/docs, imágenes, configs genéricas)
   devuelven `None`: cuentan en Sección 1 pero se excluyen de Sección 2.
3. Fusión de identidades (`IdentityMapping`): varios alias mapeados al mismo nombre
   real asignado se agregan en una sola entrada (comparación sin tildes ni mayúsculas).
4. Motor determinista 100 % Python (el LLM nunca calcula porcentajes):
   - **Sección 1 (Global):** `70 % líneas (añadidas + eliminadas) + 30 % commits/PRs`.
     El componente del 30 % usa PRs si existen eventos `PULL_REQUEST`; si no hay
     PRs, usa commits. Bots visibles por defecto con sufijo `[IA/Bot]`; con
     `hide_bots=True` se excluyen y se renormaliza sobre los contribuidores visibles.
   - **Sección 2 (Categorías):** solo humanos (`is_ai_bot is False`), bots/IA
     excluidos siempre, normalizado al 100 % por categoría y redondeo a 2 decimales.
5. Sin llamadas de red, sin IA, sin cambios en `models.py`/`config.py`.

---

## 2. Archivos (3 de producción + 3 de test)

```text
src/repo_contrib/
├── identity.py           # normalize_name_key, IdentityResolver, build_identity_mappings
├── classifier.py         # classify_path / classify_file → CategoryEnum | None
└── percentage_engine.py  # PercentageEngine, analyze_contributions, resultados Pydantic
tests/
├── test_identity.py
├── test_classifier.py
└── test_percentage_engine.py
```

---

## 3. Contratos

### 3.1 `identity.py`

```python
def normalize_name_key(value: str) -> str:
    """NFKD sin tildes, casefold, espacios colapsados."""

def build_identity_mappings(assignments: Sequence[IdentityMapping] | Mapping[str, str])
    -> list[IdentityMapping]: ...

class IdentityResolver:
    def __init__(self, mappings: Sequence[IdentityMapping] = ()) -> None: ...
    def assigned_name_for(self, author: AuthorIdentity) -> str | None: ...
    def fuse_name(self, assigned_name: str) -> str: ...  # display canónico del primer visto
```

- Indexa cada `IdentityMapping` por `username`, `email` (si existe) y `assigned_name`
  normalizado (sin tildes/casefold).
- Si dos mappings tienen el mismo nombre asignado normalizado, ambos resuelven al
  display canónico del primero (fusión de alias).
- Un autor resuelve por `username`, `email`, `name` o parte local del email.
- `build_identity_mappings` acepta `{alias: nombre_asignado}` o `IdentityMapping`;
  alias vacío se ignora; nombre vacío se representa como `"anonymous"` (ISSUE-01).

### 3.2 `classifier.py`

```python
def classify_path(path: str) -> CategoryEnum | None: ...
classify_file = classify_path
```

Orden determinista de decisión:

1. **Excluidos (`None`):** README, LICENSE, CHANGELOG, CONTRIBUTING, docs
   (`*.md`, `*.rst`, `docs/`), imágenes/media (`*.svg`, `*.png`, …), configs
   genéricas (`pyproject.toml`, `package.json`, `tsconfig.json`, `.gitignore`,
   `.env*`, `requirements*.txt`, `Makefile`, `setup.cfg`, `tox.ini`, `pytest.ini`,
   `LICENSE`, …).
2. **Reglas específicas por ruta/nombre (antes de la extensión):**
   - `ml_ia_automatizaciones`: `.github/workflows/*.yml|yaml`, `.gitlab-ci.yml`,
     rutas `ml/`, `ai/`, `notebooks/`, `training/`, `models/`, `agents/`,
     `prompts/`, `pipelines/`, `automations/`; nombres `train`, `model`,
     `inference`, `predict`, `llm`, `agent`, `prompt`, `automation`; `*.ipynb`.
   - `limpieza_datos`: `*.sql`, `*.csv`, `*.tsv`, `*.jsonl`, `*.ndjson`,
     `*.sh`, `*.bash`, `*.zsh`, `*.ps1`, `*.bat`, rutas `etl/`, `migrations/`,
     `data/`, `scripts/`; nombres `clean`, `etl`, `migrat`, `seed`, `normalize`,
     `sanitize`.
   - `conexiones_api_servidores`: `*.graphql`, `*.gql`, `*.proto`, `*.wsdl`,
     `openapi*.y*ml`, `swagger*.json`, `*_server.py`, `*server*.py`,
     `*-service.ts`, `*_socket.*`, `*api*.js|ts`, `docker-compose*.yml|yaml`,
     `Dockerfile*`, `*.dockerfile`, rutas `webhooks/`, `sockets/`,
     `integrations/`, `k8s/`, `kubernetes/`, `helm/`.
3. **Extensión determinista:**
   - `frontend`: `.html .htm .css .scss .sass .less .js .jsx .ts .tsx .vue
     .svelte .astro .ejs .pug .jade .hbs .twig .wxml .wxss`
   - `backend`: `.py .java .go .rs .c .cpp .cc .h .hpp .cs .php .rb .swift
     .kt .kts .scala .pl .lua .r .dart`
4. Cualquier otra ruta → `None` (cuenta en Sección 1, no en Sección 2).

Las extensiones binarias de modelos (`.pth`, `.pt`, `.onnx`, …) ya fueron
excluidas por ISSUE-02; la categoría ML se nutre de `.ipynb`, `.py` y workflows.

### 3.3 `percentage_engine.py`

```python
LINE_WEIGHT = 0.70
EVENT_WEIGHT = 0.30
BOT_LABEL_SUFFIX = "[IA/Bot]"

class ContributorGlobalStats(BaseModel):
    key: str                 # clave interna normalizada
    display_name: str        # nombre asignado humano o "<raw> [IA/Bot]"
    is_bot: bool
    lines_added: int = 0
    lines_removed: int = 0
    commit_count: int = 0
    pr_count: int = 0
    line_component: float = 0.0
    event_component: float = 0.0
    percentage: float = 0.0

class Section1Result(BaseModel):
    contributors: list[ContributorGlobalStats]
    total_lines: int = 0
    total_commits: int = 0
    total_prs: int = 0
    event_basis: str = "commit"   # "pull_request" si existen PRs visibles

class CategoryShare(BaseModel):
    assigned_name: str
    lines: int = 0
    percentage: float = 0.0

class CategoryBreakdownResult(BaseModel):
    categories: dict[CategoryEnum, list[CategoryShare]]
    totals_by_category: dict[CategoryEnum, int]

class AnalysisResult(BaseModel):
    section1: Section1Result
    section2: CategoryBreakdownResult

class PercentageEngine:
    def __init__(self, resolver: IdentityResolver | None = None, *, hide_bots: bool = False): ...
    def analyze(self, events: Sequence[IngestedEvent]) -> AnalysisResult: ...

def analyze_contributions(events, *, identity_mappings=None, hide_bots=False) -> AnalysisResult: ...
```

Reglas de cálculo:

1. **Líneas:** solo eventos con `counts_towards_totals=True` (commits locales);
   suma `added_lines + removed_lines` de todos sus archivos.
2. **Eventos (30 %):** si entre los eventos visibles existen `PULL_REQUEST`, se
   cuenta `pr_count`; si no existen PRs, se cuenta `commit_count`. Los `PUSH` no
   participan.
3. `line_component = total_lineas_autor / total_lineas_visibles * 100` (0 si total 0).
   `event_component = eventos_autor / total_eventos_visibles * 100` (0 si total 0).
   `percentage = round(0.70 * line_component + 0.30 * event_component, 2)`.
4. **Bots:** si `hide_bots=False` participan en numerador y denominador de Sección 1
   con `display_name="<raw> [IA/Bot]"`; si `hide_bots=True` se excluyen por completo
   y los porcentajes se renormalizan entre los humanos visibles.
5. **Sección 2:** solo eventos humanos (`is_ai_bot is False`) con
   `counts_towards_totals=True`. Cada archivo se clasifica con `classify_path`;
   `None` no suma. Para cada una de las 5 categorías se normaliza entre humanos:
   `round(lineas_autor_categoria / total_humano_categoria * 100, 2)` (0 si total 0).
   Los bots nunca aparecen (aunque `hide_bots=False`).
6. Orden estable: Sección 1 por `(-percentage, display_name)`; Sección 2 por
   `(-percentage, assigned_name)`.

---

## 4. Tests TDD

### `tests/test_identity.py`
1. `test_normalize_name_key_ignores_accents_and_case`
2. `test_build_identity_mappings_from_dict_marks_empty_as_anonymous`
3. `test_same_assigned_name_fuses_multiple_aliases`
4. `test_resolver_matches_username_email_or_name`

### `tests/test_classifier.py`
5. `test_frontend_extensions`
6. `test_backend_extensions`
7. `test_api_server_paths_and_protocol_files`
8. `test_data_cleanup_paths_and_extensions`
9. `test_ml_automation_paths_and_notebooks`
10. `test_readme_images_and_generic_configs_are_outside_categories`
11. `test_classification_is_deterministic_and_case_insensitive`

### `tests/test_percentage_engine.py`
12. `test_section1_uses_70_30_weighting_with_commits_when_no_prs`
13. `test_section1_uses_prs_when_available`
14. `test_hide_bots_excludes_and_renormalizes_humans`
15. `test_bots_visible_by_default_marked_as_ia_bot`
16. `test_identity_fusion_aggregates_alias_lines_and_events`
17. `test_section2_excludes_bots_always_and_normalizes_to_100`
18. `test_section2_excludes_files_outside_five_categories_but_counts_section1`
19. `test_section2_rounds_to_two_decimals`
20. `test_engine_is_fully_deterministic`
21. `test_push_events_do_not_add_lines_or_event_weight`
22. `test_empty_events_return_zeroed_results`

---

## 5. Criterios de aceptación

- [ ] 5 categorías exactas; archivos fuera → `None` solo en Sección 2.
- [ ] Fórmula 70/30 determinista con fallback de PRs a commits.
- [ ] Bots visibles con `[IA/Bot]` por defecto y ocultables con `hide_bots=True`.
- [ ] Sección 2 solo humanos, normalizada al 100 % por categoría, 2 decimales.
- [ ] Fusión de alias por nombre asignado normalizado.
- [ ] `pytest` y `ruff check .` en verde sin modificar ISSUE-01/02.
- [ ] Máximo 5 archivos de producción (se usan 3).

**Fin del plan ISSUE-03 — Estado: Approved**
