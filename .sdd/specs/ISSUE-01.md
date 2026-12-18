# ISSUE-01: Core, Contratos Pydantic v2 y Reglas YAML

## Resumen

Definir los contratos de datos Pydantic v2, la configuración YAML editable de
categorías y bots, el cargador validado y el empaquetado con `pyproject.toml`.
Este issue establece las reglas deterministas de atribución y exclusión de autores
automatizados que usarán todos los issues posteriores.

## Objetivo

Crear un núcleo reutilizable con:

- Nueve modelos Pydantic v2 en `src/repo_contrib/models.py`.
- Un esquema YAML editable en `config/categories_and_bots.yaml` con las 5
  categorías técnicas y la lista de bots/IA excluidos.
- Un cargador YAML validado en `src/repo_contrib/config.py`.
- Empaquetado del proyecto en `pyproject.toml` (Python 3.12+, `hatchling`,
  dependencias fijadas en AGENTS.md).

## Alcance y exclusiones

**Incluido en ISSUE-01:** `pyproject.toml`, `config/categories_and_bots.yaml`,
`src/repo_contrib/__init__.py`, `src/repo_contrib/models.py`,
`src/repo_contrib/config.py` y sus tests (`tests/conftest.py`,
`tests/test_models.py`, `tests/test_config.py`).

**Fuera de ISSUE-01 (issues posteriores):**

- Ingesta Git/GitHub API: ISSUE-02.
- Cálculo de porcentajes y redondeo determinista a 2 decimales: ISSUE-03.
- Normalización/alias de nombres y prompt interactivo: ISSUE-04.
- Narrativa con Ollama, PDF con `fpdf2` y entrypoint CLI: ISSUE-05.
- `[project.scripts]` (`contrib = ...`) y el entrypoint `main.py` se implementan
  en ISSUE-05; en ISSUE-01 `pyproject.toml` no declara scripts todavía.

## Entradas y salidas

- **Entrada:** archivo YAML `config/categories_and_bots.yaml` (ruta `Path` o `str`).
- **Salida:** instancias Pydantic tipadas de configuración y modelos de dominio
  listos para ser usados por los issues posteriores.

## Configuración YAML (`config/categories_and_bots.yaml`)

Única fuente editable de categorías y bots. Esquema validado con
`extra="forbid"`:

```yaml
categories:
  - name: frontend
    description: "Interfaces de usuario, componentes y experiencias visuales."
    weight_multiplier: 1.0
  - name: backend
    description: "Servicios, APIs y lógica de negocio que ejecuta el sistema."
    weight_multiplier: 1.0
  - name: conexiones_api_servidores
    description: "Infraestructura, red, servicios remotos y comunicaciones."
    weight_multiplier: 1.0
  - name: limpieza_datos
    description: "Procesamiento, normalización y mantenimiento de datos."
    weight_multiplier: 1.0
  - name: ml_ia_automatizaciones
    description: "Modelos de machine learning, agentes y automatizaciones."
    weight_multiplier: 1.0

bots:
  - username: dependabot[bot]
    is_bot: true
  - username: renovate[bot]
    is_bot: true
  - username: github-actions[bot]
    is_bot: true
  - username: pre-commit-ci[bot]
    is_bot: true
  - username: semantic-releaser[bot]
    is_bot: true
  - username: fossa-bot
    is_bot: true
  - username: snyk-bot
    is_bot: true
  - username: claude*
    is_bot: true
  - username: copilot*
    is_bot: true
  - username: "*copilot*"
    is_bot: true
  - username: "*[bot]*"
    is_bot: true
```

### Detección determinista de bots

- `BotConfig.matches(username)` compara con `re.fullmatch`, ignorando mayúsculas,
  y trata `*` como comodín (`re.escape` + reemplazo `\*` → `.*`).
- Cualquier username que contenga `[bot]` se considera bot aunque el patrón no lo
  cubra explícitamente, para evitar falsos negativos.
- Casos cubiertos: `claude`, `claude-*`, `claudedev[bot]`, `copilot`, `copilot-*`,
  `github copilot`, `dependabot[bot]`, `renovate[bot]`, `github-actions[bot]` y
  cualquier `*[bot]*`.
- `ConfigLoader.is_bot(username)` devuelve `True` si algún `BotConfig` activo
  (`is_bot=True`) coincide. Un username humano normal (por ejemplo `ana-dev`)
  devuelve `False`.

## Contratos Pydantic v2 (`src/repo_contrib/models.py`)

Los nueve modelos usan `ConfigDict(extra="forbid")`:

1. **`CategoryEnum(str, Enum)`**: `frontend`, `backend`,
   `conexiones_api_servidores`, `limpieza_datos`, `ml_ia_automatizaciones`.
2. **`RawContributor`**: `username` (min_length 1), `email: str | None = None`,
   `events_count: int = 0` (ge 0).
3. **`CommitRecord`**: `sha` (min_length 1), `timestamp` (min_length 1),
   `changed_files: list[str]`.
4. **`PullRequestRecord`**: `sha` (min_length 1), `title` (min_length 1),
   `merged_at: str | None`, `changed_files: list[str]`.
5. **`IdentityMapping`**: `username` (min_length 1), `assigned_name`
   (min_length 1), `email: str | None = None`; propiedad `is_normalized`
   (`assigned_name != "anonymous"`).
6. **`GlobalContribution`**: `humans: dict[str, float] = {}`, `grand_total: int = 0`
   (ge 0); valida porcentajes en `[0, 100]`; `to_json()`.
7. **`CategoryBreakdown`**: `humans: dict[str, dict[CategoryEnum, int]]`,
   `bots: dict[str, int]`; valida que no haya usuarios en ambos; `from_counts()`
   separa bots estrictamente; `to_dict()` expone nombres de categoría en texto.
8. **`PersonNarrative`**: `assigned_name` (min_length 1),
   `contributions_summary` (min_length 1); `from_contributor(author:
   IdentityMapping, total_contribution: int)` usa solo `assigned_name` y nunca
   expone `username` ni `email`.
9. **`FinalPdfReport`**: `title` (min_length 1), `subtitle` (min_length 1),
   `author_data: list[PersonNarrative]`; `to_dict()`.

## Configuración validada (`src/repo_contrib/config.py`)

- **`CategorySchema`**: `name: CategoryEnum`, `description: str = ""`,
  `weight_multiplier: float = 1.0` (ge 0).
- **`BotConfig`**: `username: str` (min_length 1), `is_bot: bool = True`,
  `matches(username)`.
- **`ConfigLoader`**: `categories`, `bots`; rechaza categorías duplicadas
  (`model_validator`), `load_from_yaml(path)` acepta `Path | str` leyendo UTF-8,
  e `is_bot(username)` aplica los patrones activos.

## Reglas deterministas

- Todos los conteos y porcentajes son Python puro; el LLM nunca calcula cifras.
- La detección de bots es determinista (patrones YAML + sufijo `[bot]`).
- El redondeo a 2 decimales de porcentajes se implementa en ISSUE-03 (ver
  `.sdd/adr/ADR-001.md`).
- Los subprocess de Git usarán listas de argumentos y nunca `shell=True`
  (`.sdd/adr/ADR-002.md`).
- Las llamadas HTTP a GitHub/Ollama usarán `httpx` con reintentos y timeouts
  (`.sdd/adr/ADR-003.md`).

## Tests TDD

`tests/test_models.py`:

- `test_category_enum_has_exactly_five_values`
- `test_raw_contributor_defaults`
- `test_commit_record_contract`
- `test_pull_request_record_contract`
- `test_identity_mapping_normalization`
- `test_global_contribution_serialization`
- `test_category_breakdown_excludes_bots_strictly`
- `test_person_narrative_uses_only_assigned_name`
- `test_final_pdf_report_contract`

`tests/test_config.py`:

- `test_load_from_yaml_accepts_path`
- `test_load_from_yaml_accepts_string_path`
- `test_load_from_yaml_applies_defaults`
- `test_load_from_yaml_rejects_unknown_category`
- `test_load_from_yaml_rejects_unknown_keys`
- `test_load_from_yaml_rejects_duplicate_categories`
- `test_category_schema_rejects_unknown_name`
- `test_bot_config_defaults_and_matching`
- `test_bot_matching_detects_known_bots_without_false_negatives`

Los fixtures compartidos (`config_path`, `minimal_config_yaml`, `project_root`)
viven en `tests/conftest.py`.

## Verificación

Desde la raíz del proyecto:

```bash
python -m uv sync
python -m uv run --project . ruff check .
python -m uv run --project . pytest
```

## Referencias

- `.sdd/specs/ISSUE-01-plan.md`
- `.sdd/specs/ISSUE-01-review.md`
- `.sdd/adr/ADR-001.md`
- `.sdd/adr/ADR-002.md`
- `.sdd/adr/ADR-003.md`
- `config/categories_and_bots.yaml`

---

**Fin de la especificación ISSUE-01 — Estado: Aprobado**
