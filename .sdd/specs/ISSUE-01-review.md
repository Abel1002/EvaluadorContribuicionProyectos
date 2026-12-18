# ISSUE-01 Review: Core, Contratos Pydantic v2 y Reglas YAML — Aprobado

**Estado:** `Approved`
**Fecha de Revisión:** 2026-12-18
**Autor de la Revisión:** Sistema + Usuario

---

## Resumen Ejecutivo

Este documento consolida el alcance final aprobado de ISSUE-01: fundamentos del
núcleo con `pyproject.toml`, configuración YAML editable (única fuente de
categorías y bots) y 9 contratos Pydantic v2 implementados en
`src/repo_contrib/`.

**ISSUE-01 EXCLUYE:** CLI, parsing Git, GitHub API, Ollama, generación de PDF y
cálculo de porcentajes. `[project.scripts]` y el entrypoint `main.py` se
implementan en **ISSUE-05**; el redondeo determinista de porcentajes a 2 decimales
se implementa en **ISSUE-03**.

---

## 1. Objetivo Aprobado

1. `pyproject.toml` en la raíz con dependencias y paquete `src/repo_contrib/`.
2. `config/categories_and_bots.yaml` como única fuente editable de las 5
   categorías fijas y los bots/IA excluidos.
3. Nueve modelos Pydantic v2 en `src/repo_contrib/models.py`.
4. Cargador YAML validado en `src/repo_contrib/config.py`.

---

## 2. Artefactos Aprobados

### 2.1 `pyproject.toml` (raíz del proyecto)

```toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "repo-contrib-pdf"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = [
    "pydantic>=2.0",
    "httpx",
    "typer",
    "rich",
    "fpdf2",
    "pyyaml",
    "pytest>=8.0",
    "respx",
    "ruff",
]

[tool.hatch.build.targets.wheel]
packages = ["src/repo_contrib"]
```

`[project.scripts]` no se declara en ISSUE-01; queda para ISSUE-05 junto con el
entrypoint CLI.

### 2.2 `config/categories_and_bots.yaml`

5 categorías técnicas fijas (`frontend`, `backend`,
`conexiones_api_servidores`, `limpieza_datos`, `ml_ia_automatizaciones`) con
`description` y `weight_multiplier: 1.0`.

Bots/IA excluidos:

- `dependabot[bot]`, `renovate[bot]`, `github-actions[bot]`,
  `pre-commit-ci[bot]`, `semantic-releaser[bot]`, `fossa-bot`, `snyk-bot`.
- Patrones con comodín: `claude*`, `copilot*`, `*copilot*`, `*[bot]*`.

`BotConfig.matches()` admite `*` (case-insensitive) y cualquier username con
`[bot]` se considera bot. Se verifican sin falsos negativos: `claude`,
`claude-*`, `claudedev[bot]`, `copilot`, `copilot-*`, `github copilot`,
`dependabot[bot]`, `renovate[bot]`, `github-actions[bot]` y cualquier `*[bot]*`.
Un humano normal (`ana-dev`) devuelve `False`.

### 2.3 Nueve modelos Pydantic v2 (`src/repo_contrib/models.py`)

Todos con `ConfigDict(extra="forbid")`:

| Modelo | Propósito | Tipo / campos |
|--------|-----------|---------------|
| `CategoryEnum` | Enum de 5 categorías exactas | `str, Enum` |
| `RawContributor` | Autor crudo (`username`, `email`, `events_count`) | BaseModel |
| `CommitRecord` | Commit básico (`sha`, `timestamp`, `changed_files`) | BaseModel |
| `PullRequestRecord` | PR básico (`sha`, `title`, `merged_at`, `changed_files`) | BaseModel |
| `IdentityMapping` | Alias → nombre asignado (`username`, `assigned_name`, `email`; `is_normalized`) | BaseModel |
| `GlobalContribution` | Porcentajes por humano (`humans`, `grand_total`; `to_json()`) | BaseModel |
| `CategoryBreakdown` | Desglose por categoría con bots aparte (`from_counts()`, `to_dict()`) | BaseModel |
| `PersonNarrative` | Narrativa por persona solo con nombre asignado (`from_contributor()`) | BaseModel |
| `FinalPdfReport` | Contenido PDF (`title`, `subtitle`, `author_data`; `to_dict()`) | BaseModel |

`PersonNarrative.from_contributor(author: IdentityMapping, total_contribution:
int)` genera `assigned_name` + `"{assigned_name}: {total_contribution} cambios"`,
sin exponer `username` ni `email` crudos.

### 2.4 Cargador validado (`src/repo_contrib/config.py`)

- `CategorySchema`: `name: CategoryEnum`, `description: str = ""`,
  `weight_multiplier: float = 1.0` (ge 0).
- `BotConfig`: `username: str` (min_length 1), `is_bot: bool = True`,
  `matches()` con comodín `*` y regla `[bot]`.
- `ConfigLoader`: `categories`, `bots`; rechaza duplicados; `load_from_yaml()`
  acepta `Path | str`; `is_bot()` aplica bots activos.

### 2.5 Reglas deterministas (ADRs existentes)

- `.sdd/adr/ADR-001.md`: contratos Pydantic v2, detección determinista de bots,
  nombres asignados en narrativas y redondeo a 2 decimales con `round(value, 2)`
  (implementación en ISSUE-03; el LLM nunca calcula porcentajes).
- `.sdd/adr/ADR-002.md`: `subprocess` con lista de argumentos, nunca `shell=True`.
- `.sdd/adr/ADR-003.md`: `httpx` con timeouts, reintentos y rate-limit para GitHub
  API y Ollama local.

---

## 3. Flujo TDD Aprobado

1. Escribir tests failing primero en `tests/test_models.py` y
   `tests/test_config.py` (fixtures en `tests/conftest.py`).
2. Implementar la mínima lógica que los haga pasar.
3. Verificar `python -m uv sync`,
   `python -m uv run --project . ruff check .` y
   `python -m uv run --project . pytest`.
4. Mantener ≤4–5 archivos de código por issue.

### Tests reales de `tests/test_models.py`

- `test_category_enum_has_exactly_five_values`
- `test_raw_contributor_defaults`
- `test_commit_record_contract`
- `test_pull_request_record_contract`
- `test_identity_mapping_normalization`
- `test_global_contribution_serialization`
- `test_category_breakdown_excludes_bots_strictly`
- `test_person_narrative_uses_only_assigned_name`
- `test_final_pdf_report_contract`

### Tests reales de `tests/test_config.py`

- `test_load_from_yaml_accepts_path`
- `test_load_from_yaml_accepts_string_path`
- `test_load_from_yaml_applies_defaults`
- `test_load_from_yaml_rejects_unknown_category`
- `test_load_from_yaml_rejects_unknown_keys`
- `test_load_from_yaml_rejects_duplicate_categories`
- `test_category_schema_rejects_unknown_name`
- `test_bot_config_defaults_and_matching`
- `test_bot_matching_detects_known_bots_without_false_negatives`

### Código fuente (≤5 archivos)

```text
src/repo_contrib/
├── __init__.py       # Metadatos del paquete
├── models.py         # 9 modelos Pydantic v2
└── config.py         # Cargador YAML validado
config/
└── categories_and_bots.yaml
tests/
├── conftest.py
├── test_models.py
└── test_config.py
pyproject.toml
```

---

## 4. Exclusiones Claras (ISSUE-01 Only)

**No implementa en ISSUE-01:**

- CLI con `typer`/entrypoint `main.py` (`[project.scripts]` en ISSUE-05).
- Parsing Git local (`git log`, `git diff`) — ISSUE-02.
- Llamadas a GitHub API con `httpx` — ISSUE-02.
- Inferencia Ollama — ISSUE-05.
- Generación de PDF con `fpdf2` — ISSUE-05.
- Cálculo y redondeo de porcentajes — ISSUE-03.
- Prompt interactivo y fusión de alias — ISSUE-04.

---

## 5. Checklist de Revisión (Aprobado)

- [x] `pyproject.toml` en raíz con paquete `src/repo_contrib/`.
- [x] 9 modelos Pydantic v2 implementados y testeados.
- [x] `config/categories_and_bots.yaml` como única fuente de categorías/bots.
- [x] Detección de bots sin falsos negativos (`claude`, `claudedev[bot]`,
      `copilot`, `copilot-swe-agent[bot]`, `github copilot`, `*[bot]*`).
- [x] Reglas deterministas documentadas en ADR-001/ADR-002/ADR-003.
- [x] Tests failing antes de la implementación y pasando después.
- [x] ≤5 archivos de código para ISSUE-01.
- [x] Sin referencias a ADRs inexistentes.

---

## 6. Próximos Pasos Tras Aprobación

1. ISSUE-02: ingesta Git/GitHub y detector de bots aplicado a eventos.
2. ISSUE-03: clasificador de categorías y motor de porcentajes con redondeo a 2
   decimales.
3. ISSUE-04: normalización de nombres y prompt interactivo.
4. ISSUE-05: narrativa Ollama, PDF `fpdf2` y entrypoint `contrib`.

---

## 7. Referencias

- `.sdd/specs/ISSUE-01.md`: especificación core aprobada
- `.sdd/specs/ISSUE-01-plan.md`: plan detallado alineado con la implementación
- `.sdd/prd.md`: documento de producto maestro
- `.sdd/adr/ADR-001.md`: contratos Pydantic v2 y reglas deterministas
- `.sdd/adr/ADR-002.md`: `subprocess` con lista de argumentos
- `.sdd/adr/ADR-003.md`: `httpx` con manejo de errores y reintentos

---

**Fin del documento de revisión — Estado: Approved**
