# ISSUE-01 Plan: Core, Contratos Pydantic v2 y Reglas YAML

## 1. Alcance exclusivo de ISSUE-01

Solo fundamentos para validar y cargar configuración y modelar el dominio:

1. `pyproject.toml`: empaquetado con `hatchling`, Python 3.12+, dependencias
   (`pydantic>=2.0`, `httpx`, `typer`, `rich`, `fpdf2`, `pyyaml`, `pytest`,
   `respx`, `ruff`) y paquete en `src/repo_contrib/`.
2. `config/categories_and_bots.yaml`: 5 categorías técnicas fijas + patrones de
   bots/IA a excluir.
3. `src/repo_contrib/__init__.py` + `src/repo_contrib/models.py`: los 9 modelos
   Pydantic v2.
4. `src/repo_contrib/config.py`: cargador YAML con validación Pydantic estricta.
5. Tests TDD en `tests/test_models.py` y `tests/test_config.py` con fixtures en
   `tests/conftest.py`.

**No incluye:** CLI/entrypoint, parsing Git, GitHub API, Ollama, PDF, cálculo de
porcentajes ni integración externa. En concreto:

- `[project.scripts]` y el entrypoint `main.py` se implementan en **ISSUE-05**;
  ISSUE-01 no declara scripts en `pyproject.toml`.
- El redondeo determinista de porcentajes a 2 decimales se implementa en
  **ISSUE-03**.

## 2. Estructura real de archivos (máximo 4–5 archivos de código)

```text
pyproject.toml                     # Empaquetado hatchling, paquete src/repo_contrib
config/
└── categories_and_bots.yaml       # Única fuente editable: categories + bots
src/
└── repo_contrib/
    ├── __init__.py                # Metadatos del paquete
    ├── models.py                  # 9 modelos Pydantic v2
    └── config.py                  # CategorySchema, BotConfig, ConfigLoader
tests/
├── __init__.py
├── conftest.py                    # project_root, config_path, minimal_config_yaml
├── test_models.py                 # 9 tests de contratos
└── test_config.py                 # 9 tests de carga/validación/matching
.sdd/
├── specs/
│   ├── ISSUE-01.md                # Especificación aprobada
│   ├── ISSUE-01-plan.md           # Este archivo
│   └── ISSUE-01-review.md         # Revisión
└── adr/
    ├── ADR-001.md                 # Contratos Pydantic + redondeo (ISSUE-03)
    ├── ADR-002.md                 # subprocess con lista de argumentos
    └── ADR-003.md                 # httpx con rate-limit y reintentos
```

## 3. Contratos implementados

### `src/repo_contrib/models.py` (9 modelos, todos `extra="forbid"`)

| Modelo | Campos | Validación / métodos |
|--------|--------|----------------------|
| `CategoryEnum(str, Enum)` | `frontend`, `backend`, `conexiones_api_servidores`, `limpieza_datos`, `ml_ia_automatizaciones` | Exactamente 5 valores |
| `RawContributor` | `username`, `email=None`, `events_count=0` | `username` min_length 1; `events_count >= 0` |
| `CommitRecord` | `sha`, `timestamp`, `changed_files` | `sha` y `timestamp` min_length 1 |
| `PullRequestRecord` | `sha`, `title`, `merged_at`, `changed_files` | `sha` y `title` min_length 1; `merged_at` nullable |
| `IdentityMapping` | `username`, `assigned_name`, `email=None` | min_length 1; `is_normalized` = `assigned_name != "anonymous"` |
| `GlobalContribution` | `humans: dict[str, float]`, `grand_total: int` | porcentajes en `[0, 100]`; `grand_total >= 0`; `to_json()` |
| `CategoryBreakdown` | `humans: dict[str, dict[CategoryEnum, int]]`, `bots: dict[str, int]` | rechaza solapamiento humano/bot; `from_counts()`; `to_dict()` |
| `PersonNarrative` | `assigned_name`, `contributions_summary` | `from_contributor(author: IdentityMapping, total_contribution: int)` usa solo `assigned_name` |
| `FinalPdfReport` | `title`, `subtitle`, `author_data: list[PersonNarrative]` | `to_dict()` listo para `fpdf2` |

`PersonNarrative.from_contributor` construye
`f"{author.assigned_name}: {total_contribution} cambios"` sin incluir `username`
ni `email` crudos.

### `src/repo_contrib/config.py`

```python
class CategorySchema(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: CategoryEnum
    description: str = ""
    weight_multiplier: float = Field(default=1.0, ge=0.0)

class BotConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=1)
    is_bot: bool = True

    def matches(self, username: str) -> bool:
        candidate = username.strip()
        pattern = re.escape(self.username.strip()).replace(r"\*", ".*")
        if re.fullmatch(pattern, candidate, flags=re.IGNORECASE) is not None:
            return True
        return "[bot]" in candidate.lower()

class ConfigLoader(BaseModel):
    model_config = ConfigDict(extra="forbid")
    categories: list[CategorySchema] = Field(default_factory=list)
    bots: list[BotConfig] = Field(default_factory=list)
    # model_validator rechaza categorías duplicadas
    # load_from_yaml(path: Path | str) lee UTF-8 y valida
    # is_bot(username) comprueba bots activos con matches()
```

### `config/categories_and_bots.yaml`

Contiene las 5 categorías con `description` y `weight_multiplier: 1.0`, y los
bots:

- `dependabot[bot]`, `renovate[bot]`, `github-actions[bot]`,
  `pre-commit-ci[bot]`, `semantic-releaser[bot]`, `fossa-bot`, `snyk-bot`.
- `claude*`, `copilot*`, `*copilot*`, `*[bot]*` (con comodines).

Cobertura verificada de `matches()`/`is_bot()`: `claude`, `claude-*`,
`claudedev[bot]`, `copilot`, `copilot-swe-agent[bot]`, `github copilot`,
`dependabot[bot]`, `renovate[bot]`, `github-actions[bot]` y cualquier `*[bot]*`
dan `True`; un humano normal como `ana-dev` da `False`.

## 4. Flujo TDD ejecutado

1. Escribir tests failing en `tests/test_models.py` y `tests/test_config.py`.
2. Implementar la mínima lógica en `models.py`, `config.py` y el YAML.
3. Verificar `python -m uv run --project . pytest` y
   `python -m uv run --project . ruff check .`.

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

## 5. Decisiones y ADRs

- **ADR-001** (`.sdd/adr/ADR-001.md`): los 9 modelos Pydantic v2 con sus campos y
  validaciones, detección determinista de bots, nombres asignados en narrativas y
  decisión de redondeo determinista a 2 decimales (implementación en ISSUE-03).
- **ADR-002** (`.sdd/adr/ADR-002.md`): `subprocess.run` con lista de argumentos,
  nunca `shell=True` (aplicable a partir de ISSUE-02).
- **ADR-003** (`.sdd/adr/ADR-003.md`): `httpx` con timeouts, reintentos y manejo
  de rate-limit para GitHub API y Ollama local (aplicable a ISSUE-02/ISSUE-05).

## 6. Criterios de aceptación

- [x] `pyproject.toml` en la raíz, paquete `src/repo_contrib`, Python 3.12+.
- [x] `config/categories_and_bots.yaml` es la única fuente de categorías/bots.
- [x] 9 modelos Pydantic v2 con `extra="forbid"` y validaciones.
- [x] Cargador YAML estricto que acepta `Path` y `str`.
- [x] Detección sin falsos negativos de `claude`, `claudedev[bot]`, `copilot`,
      `copilot-swe-agent[bot]`, `github copilot` y `*[bot]*`; humano normal `False`.
- [x] Tests reales listados arriba pasan con `pytest`.
- [x] `ruff check .` sin errores.
- [x] `[project.scripts]` diferido a ISSUE-05 y redondeo diferido a ISSUE-03.

## 7. Referencias

- `.sdd/specs/ISSUE-01.md`
- `.sdd/specs/ISSUE-01-review.md`
- `.sdd/adr/ADR-001.md`
- `.sdd/adr/ADR-002.md`
- `.sdd/adr/ADR-003.md`

---

**Fin del plan ISSUE-01 — Estado: Aprobado**
