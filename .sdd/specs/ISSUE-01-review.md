# ISSUE-01 Review: Core, Contratos Pydantic y Reglas YAML — Aprobado

**Estado:** `Approved`  
**Fecha de Revisión:** 2026-12-18  
**Autor del Revisión:** Sistema + Usuario  

---

## Resumen Ejecutivo

Este documento consolida el alcance final aprobado para ISSUE-01, estableciendo los fundamentos necesarios para el núcleo de la aplicación: `pyproject.toml`, configuración YAML editable y contratos Pydantic v2 para datos estructurados. 

**ISSUE-01 EXCLUYE:** CLI, parsing Git, GitHub API, Ollama, PDF generation, cálculos de porcentajes, y cualquier integración externa.

---

## 1. Objetivo Aprobado

Definir los siguientes artefactos como base reutilizable:

1. `pyproject.toml` en la raíz del proyecto con todas las dependencias requeridas
2. `config/categories_and_bots.yaml` con el esquema YAML editable para categorías (5 fijas) y bots/IA a excluir
3. Modelos Pydantic v2 en `src/repo_contrib/models.py`:
   - `CategoryEnum`: Enum con 5 categorías exactas
   - `RawContributor`: Autor sin procesar (username, email)
   - `CommitRecord`: Registro de commit básico
   - `PullRequestRecord`: Registro de PR básico
   - `IdentityMapping`: Mapeo para fusionar aliases a nombre real
   - `GlobalContribution`: Agregación global por autor
   - `CategoryBreakdown`: Desglose por categoría técnica
   - `PersonNarrative`: Narrativa cualitativa (generada por Ollama después)
   - `FinalPdfReport`: Estructura de datos para PDF

4. Validador de configuración con Pydantic v2 que cargue YAML y verifique esquemas

---

## 2. Artifacts Aprobados

### 2.1 pyproject.toml (Raíz del Proyecto)

```toml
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

[project.scripts]
contrib = "main:app"

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"
```

**Ubicación:** `./pyproject.toml` (Nunca dentro de `src/repo_contrib/`)

### 2.2 config/categories_and_bots.yaml

Categorías técnicas (5 fijas):

- `frontend`: UI, CSS, HTML
- `backend`: API, database, server
- `conexiones_api_servidores`: API integrations, webhooks
- `limpieza_datos`: Data-cleaning, bugfixes
- `ml_ia_automatizaciones`: Automation, scripts

Autores bots/IA excluidos (lista literal):

- `dependabot[bot]`
- `renovate[bot]`
- `github-actions[bot]`
- `pre-commit-ci[bot]`
- `semantic-releaser[bot]`
- `fossa-bot`
- `snyk-bot`
- `claude-*` (todo autor con "claude")
- `copilot-*` (todo autor con "copilot")

### 2.3 Modelos Pydantic v2

Nueve modelos definidos en `.sdd/specs/ISSUE-01-plan.md`, aprobados:

| Modelo | Propósito | Tipo de dato |
|--------|-----------|--------------|
| `CategoryEnum` | Enum con 5 categorías exactas | Literal/String |
| `RawContributor` | Autor sin procesar (username, email) | Dict/BaseModel |
| `CommitRecord` | Registro de commit básico (SHA, autor, fecha) | BaseModel |
| `PullRequestRecord` | Registro de PR básico (number, title, state) | BaseModel |
| `IdentityMapping` | Mapeo para fusionar aliases a nombre real | Dict/BaseModel |
| `GlobalContribution` | Agregación global por autor humano | BaseModel |
| `CategoryBreakdown` | Desglose por categoría técnica | BaseModel |
| `PersonNarrative` | Narrativa cualitativa (LLM después) | String/BaseModel |
| `FinalPdfReport` | Estructura de datos para PDF | Dict/BaseModel |

### 2.4 Reglas Deterministas (ADR Aprobados)

- **ADR 001:** Redondeo a 2 decimales con `round()` para porcentajes deterministas
- **ADR 002:** Esquema YAML flexible con validación Pydantic v2

---

## 3. Flujo TDD Aprobado

Para cada archivo implementado en ISSUE-01:

1. Escribir tests failing primero en `tests/test_models.py` y `tests/test_config.py`
2. Implementar mínima lógica que haga pasar los tests
3. Correr `python -m uv sync`, `ruff check .`, `pytest`
4. Asegurar ≤4–5 archivos fuente por issue

### Tests Failing Iniciales (ISSUE-01)

- `test_models.py`:
  - Test para cada uno de los 9 modelos Pydantic v2
  - Test para validación de bot patterns en `GitHubAuthor`
  - Test para carga y validación de YAML config
- `test_config.py`:
  - Test para `categories_and_bots.yaml` con categorías por defecto
  - Test para exclusión automática de bots/IA conocidos

### Código Fuente (≤5 Archivos)

```
src/repo_contrib/
├── __init__.py          # Package metadata, exports
└── models.py            # Los 9 Pydantic v2 models

config/
└── categories_and_bots.yaml  # Esquema YAML editable

tests/
├── test_models.py       # Tests para modelos Pydantic v2
└── test_config.py       # Tests para configuración YAML

pyproject.toml           # En raíz del proyecto
```

---

## 4. Exclusiones Claras (ISSUE-01 Only)

**NO implementa en ISSUE-01:**

- CLI con `typer`
- Parsing Git local (`git log`, `git diff`)
- Llamadas a GitHub API (`httpx` calls)
- Inferencia Ollama (`qwen3.5:9b`)
- Generación de PDF (`fpdf2`)
- Cálculo de porcentajes (solo modelos + validación)
- Integración con flujos de trabajo

Estas funcionalidades quedan para ISSUES posteriores.

---

## 5. Checklist de Revisión (Aprobado)

- [x] `pyproject.toml` ubicado en raíz del proyecto (`./pyproject.toml`)
- [x] 9 modelos Pydantic v2 definidos y aprobados
- [x] Esquema YAML con categorías (5 fijas) + bots/IA excluidos
- [x] Reglas deterministas documentadas en ADRs
- [x] Tests failing antes de implementación
- [x] ≤5 archivos fuente para ISSUE-01
- [x] EXCLUDE: CLI, Git parsing, GitHub API, Ollama, PDF, porcentajes

---

## 6. Próximos Pasos Tras Aprobación

1. Crear `config/` con `categories_and_bots.yaml` en la raíz (o relativo a src)
2. Implementar `pyproject.toml` en proyecto root
3. Implementar `src/repo_contrib/__init__.py` + `models.py` con 9 modelos Pydantic v2
4. Escribir tests failing en `tests/test_models.py` y `tests/test_config.py`
5. Correr `python -m uv sync`, `ruff check .`, `pytest`
6. Delegar agente de desarrollo para implementación del código

---

## 7. Referencias

- `.sdd/specs/ISSUE-01.md`: Especificación core aprobada
- `.sdd/specs/ISSUE-01-plan.md`: Plan detallado (incluye tests y cronograma)
- `.sdd/prd.md`: Documento de producto maestro
- `.sdd/adr/001-determinism-rules.md`: Reglas de determinismo numérico
- `.sdd/adr/002-config-schema.md`: Esquema YAML flexible con validación Pydantic

---

**Fin del documento de revisión — Estado: Approved**
