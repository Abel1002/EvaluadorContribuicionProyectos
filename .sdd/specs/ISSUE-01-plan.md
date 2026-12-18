# ISSUE-01 Plan: Implementación del Core de Contribución (Fundamentos)

## 1. Alcance Exclusivo de ISSUE-01

**Solo fundamentos necesarios para validar y cargar configuración:**

1. `pyproject.toml`: Estructura del proyecto con `uv`, dependencias, paquete en `src/repo_contrib/`
2. `config/categories_and_bots.yaml`: Esquema de categorías (5 fijas) + bots/IA a excluir
3. `src/repo_contrib/__init__.py` + `models.py`: Modelos Pydantic v2 para configuración y contribuyentes
4. `src/repo_contrib/config.py`: Cargador YAML con validación Pydantic
5. Tests TDD en `tests/test_models.py` y `tests/test_config.py`

**NO incluye:** CLI, Git parsing, GitHub API, Ollama, PDF, cálculos de porcentajes o integración externa.

## 2. Estructura de Archivos (Máximo 5 archivos)

```
src/repo_contrib/
├── __init__.py                 # Package metadata, imports
└── models.py                   # Pydantic v2 contracts:
    ├── CategoryEnum            # Enum con 5 categorías exactas
    ├── RawContributor          # Autor sin procesar (username, email)
    ├── CommitRecord            # Registro de commit básico
    ├── PullRequestRecord       # Registro de PR básico
    ├── IdentityMapping         # Mapeo usuario → nombre asignado
    ├── GlobalContribution      # Total por contribuyente (categoría + total)
    ├── CategoryBreakdown       # Desglose por categorías y bots
    ├── PersonNarrative         # Descripción narrativa por persona
    └── FinalPdfReport          # Estructura del PDF final

config/
├── categories_and_bots.yaml   # Configuración editable:
│   ├── categories             # 5 categorías exactas (frontend, backend, conexiones_api_servidores, limpieza_datos, ml_ia_automatizaciones)
│   └── bots                   # Lista de bots/IA a excluir (claude, copilot, dependabot, [bot], etc.)

tests/
├── __init__.py
├── conftest.py                # Fixtures para tests de modelo/config
├── test_models.py             # Tests de validación Pydantic v2
└── test_config.py             # Tests de carga YAML y validación

.sdd/
├── specs/
│   ├── ISSUE-01.md           # Especificación aprobada (fundamentos)
│   └── ISSUE-01-plan.md     # ESTE ARCHIVO: Plan detallado de ISSUE-01
└── adr/
    ├── 001-determinism-rules.md    # Reglas de determinismo numérico
    └── 002-config-schema.md        # ADR sobre esquema de configuración YAML
```

## 3. Contratos Pydantic v2 Definidos

### `models.py` - Modelos Esenciales para ISSUE-01

#### `CategoryEnum` (Enum + Pydantic)

```python
from enum import Enum, auto
from pydantic import BaseModel, Field

class CategoryEnum(str, Enum):
    FRONTEND = "frontend"
    BACKEND = "backend"
    CONNECTIONS_API_SERVERS = "conexiones_api_servidores"
    DATA_CLEANUP = "limpieza_datos"
    ML_IA_AUTOMATIZACIONES = "ml_ia_automatizaciones"

class ContributionData(BaseModel):
    """Datos de contribución por categoría."""
    categories: dict[str, int] = Field(
        default_factory=lambda: {
            CategoryEnum.FRONTEND.value: 0,
            CategoryEnum.BACKEND.value: 0,
            CategoryEnum.CONNECTIONS_API_SERVERS.value: 0,
            CategoryEnum.DATA_CLEANUP.value: 0,
            CategoryEnum.ML_IA_AUTOMATIZACIONES.value: 0,
        }
    )
    
    @property
    def total_contribution(self) -> int:
        return sum(self.categories.values())

class RawContributor(BaseModel):
    """Autor de commit/PR sin procesar (desde Git)."""
    username: str
    email: str | None = None
    events_count: int = 0
    
class CommitRecord(BaseModel):
    """Registro simplificado de commit para ISSUE-01."""
    sha: str
    timestamp: str
    changed_files: list[str]
    
class PullRequestRecord(BaseModel):
    """Registro simplificado de PR para ISSUE-01."""
    sha: str
    title: str
    merged_at: str | None
    changed_files: list[str]

class IdentityMapping(BaseModel):
    """Mapeo username → nombre asignado humano."""
    username: str
    assigned_name: str
    email: str | None = None
    
    @property
    def is_normalized(self) -> bool:
        return self.assigned_name != "anonymous"

class CategoryBreakdown(BaseModel):
    """Desglose de contribuciones por categoría y bots."""
    humans: dict[str, ContributionData]           # username → datos (sin bots)
    bots: dict[str, int]                          # bot_username → total bytes
    
    def to_dict(self) -> dict[str, Any]:
        return {
            "humans": self.humens.model_dump(),
            "bots": self.bots,
        }

class GlobalContribution(BaseModel):
    """Contribución global normalizada (porcentajes)."""
    humans: dict[str, float]                      # username → porcentaje (sin bots)
    grand_total: int                              # Total de todo el proyecto
    
    def to_json(self) -> str:
        return self.model_dump_json()

class PersonNarrative(BaseModel):
    """Descripción narrativa cualitativa (para IA/Ollama)."""
    assigned_name: str                            # Nombre asignado humano
    contributions_summary: str                     # Texto generado por IA
    
    @classmethod
    def from_contributor(cls, author: IdentityMapping, raw_data: ContributionData) -> 'PersonNarrative':
        return cls(
            assigned_name=author.assigned_name,
            contributions_summary=f"{author.username} ({author.email}): {raw_data.total_contribution} cambios"
        )

class FinalPdfReport(BaseModel):
    """Estructura de informe PDF (para fpdf2)."""
    title: str                                    # "Análisis contribución trabajo (<grupo>)"
    subtitle: str                                 # Nombres asignados entre paréntesis
    author_data: list[PersonNarrative]            # Lista de PersonNarrative para cada persona
```

### Configuración YAML (`config/categories_and_bots.yaml`)

```yaml
categories:
  - name: frontend
    description: "Código cliente (JS/TS/Vue/Svelte)"
    weight_multiplier: 1.0
  
  - name: backend
    description: "Servidores, APIs, lógica de negocio (Go/Rust/Node)"
    weight_multiplier: 1.0
  
  - name: conexiones_api_servidores
    description: "DB schemas, modelos, endpoints externos"
    weight_multiplier: 1.0
  
  - name: limpieza_datos
    description: "Data cleaning scripts, transformations"
    weight_multiplier: 1.0
  
  - name: ml_ia_automatizaciones
    description: "Notebooks, modelos ML, automatizaciones IA"
    weight_multiplier: 1.0

bots:
  - username: claude*
    is_bot: true
  
  - username: copilot*
    is_bot: true
  
  - username: dependabot
    is_bot: true
  
  - username: "[bot]"
    is_bot: true
  
  - username: "github-actions*"
    is_bot: true
```

## 4. Flujo de Implementación y Tests TDD

### Paso 1: `pyproject.toml` y Estructura del Paquete

**Test failing:** `tests/test_models.py::test_category_enum_values`

```python
from repo_contrib.models import CategoryEnum

def test_category_enum_values():
    """Verificar que CategoryEnum tiene exactamente 5 valores."""
    assert list(CategoryEnum) == [
        CategoryEnum.FRONTEND,
        CategoryEnum.BACKEND,
        CategoryEnum.CONNECTIONS_API_SERVERS,
        CategoryEnum.DATA_CLEANUP,
        CategoryEnum.ML_IA_AUTOMATIZACIONES,
    ]
    assert len(list(CategoryEnum)) == 5
```

### Paso 2: `config.py` con Cargador YAML y Validación Pydantic

**Test failing:** `tests/test_config.py::test_load_categories_from_yaml`

```python
from pydantic import ValidationError
from repo_contrib.config import ConfigLoader, CategorySchema, BotConfig

def test_load_categories_from_yaml(tmp_path):
    """Verificar que ConfigLoader carga correctamente config.yaml."""
    config_path = tmp_path / "categories_and_bots.yaml"
    config_path.write_text("""
categories:
  - name: frontend
    description: "JS/TS/Vue/Svelte"
    weight_multiplier: 1.0
bots:
  - username: claude*
    is_bot: true
""")
    
    loader = ConfigLoader.load_from_yaml(str(config_path))
    assert len(loader.categories) == 1
    assert loader.categories[0].name == "frontend"
```

### Paso 3: `models.py` con Todos los Modelos Pydantic v2

**Test failing:** `tests/test_models.py::test_raw_contributor_default_values`

```python
from repo_contrib.models import RawContributor, ContributionData

def test_raw_contributor_default_values():
    """Verificar que RawContributor tiene defaults correctos."""
    contributor = RawContributor(username="octocat", email=None)
    assert contributor.events_count == 0
    
    data = ContributionData()
    assert len(data.categories) == 5
    assert all(count == 0 for count in data.categories.values())
```

### Paso 4: Integración Modelos + Config (Test de Aceptación)

**Test failing:** `tests/test_models.py::test_contribution_data_serialization`

```python
from repo_contrib.models import GlobalContribution, PersonNarrative, IdentityMapping
from repo_contrib.config import ConfigLoader

def test_contribution_data_serialization(tmp_path):
    """Verificar que modelos de contribución se serializan correctamente."""
    
    # Mock de config cargada
    config = {
        "categories": [{"name": "frontend", "description": "", "weight_multiplier": 1.0}],
        "bots": [{"username": "claude*", "is_bot": True}]
    }
    
    contributor = IdentityMapping(
        username="octocat",
        assigned_name="Sauli",
        email="octocat@github.com"
    )
    
    contribution = GlobalContribution(
        humans={"octocat": 75.0, "johndoe": 25.0},
        grand_total=100
    )
    
    narrative = PersonNarrative(
        assigned_name="Sauli",
        contributions_summary="Frontend developer responsible for UI components"
    )
    
    # Serializar y verificar
    json_str = contribution.to_json()
    assert '"humans": {"octocat": 75.0}' in json_str
```

## 5. Decisiones Técnicas Pendientes (ADR Candidates)

### ADR 001: Determinismo Numérico en Porcentajes

```markdown
# ADR 001: Reglas de Determinismo para Cálculos

## Problema
Python tiene errores de floating point que pueden hacer que porcentajes no sumen exactamente 100%.

## Solución
- Redondear siempre a 2 decimales con `round()`.
- Usar `Decimal` solo si se requiere precisión extrema.
- Suma de porcentajes: verificar que la suma total esté en [99.95%, 100.05%].

## Ejemplo
```python
from decimal import Decimal, ROUND_HALF_UP

def safe_percentage(value: float) -> float:
    return round(float(format(value, '.2f')), 2)

def validate_percentages(total: float, tolerance: float = 0.05) -> bool:
    diff = abs(total - 100.0)
    return diff <= tolerance  # Permitir [99.95, 100.05]
```
```

### ADR 002: Esquema de Configuración YAML Flexible

```markdown
# ADR 002: Configuración YAML Editable

## Problema
Las 5 categorías son fijas pero las reglas de bots pueden variar por proyecto.

## Solución
- `categories`: Array de objetos con `name`, `description`, `weight_multiplier` (5 categorías exactas).
- `bots`: Array de objetos con `username` (patterns permitidos con `*`) y `is_bot`.
- Validación Pydantic estricta: schema + fallback a defaults si falta campo.

## Ejemplo
```yaml
categories:
  - name: frontend
    description: "JS/TS/Vue"
    weight_multiplier: 1.0
bots:
  - username: claude*
    is_bot: true
```
```

## Resumen del Plan para Aprobación (ISSUE-01 Exclusivo)

### ✅ Estructura de Archivos Definida
1. `pyproject.toml`: Paquete en `src/repo_contrib/`, dependencias con `uv`
2. `config/categories_and_bots.yaml`: 5 categorías + bots a excluir
3. `src/repo_contrib/__init__.py` + `models.py`: Modelos Pydantic v2 (CategoryEnum, RawContributor, CommitRecord, PullRequestRecord, IdentityMapping, GlobalContribution, CategoryBreakdown, PersonNarrative, FinalPdfReport)
4. `src/repo_contrib/config.py`: Cargador YAML con validación Pydantic
5. Tests en `tests/test_models.py` + `tests/test_config.py`

### ✅ Contratos Pydantic v2 Definidos
- `CategoryEnum`: Enum con 5 valores exactos (frontend, backend, conexiones_api_servidores, limpieza_datos, ml_ia_automatizaciones)
- `RawContributor`, `CommitRecord`, `PullRequestRecord`: Datos de contribución sin procesar
- `IdentityMapping`: Mapeo username → nombre asignado
- `GlobalContribution`, `CategoryBreakdown`: Cálculos totales y desglose
- `PersonNarrative`, `FinalPdfReport`: Estructuras para IA y PDF

### ✅ Configuración YAML Definida
- 5 categorías exactas con weight_multiplier editable
- Bots/IA a excluir (claude*, copilot*, dependabot, [bot], github-actions*)
- Validación Pydantic estricta con fallback a defaults

### ✅ Flujo TDD Aprobado para ISSUE-01
**Pruebas failing primero:**
1. `tests/test_models.py::test_category_enum_values`
2. `tests/test_config.py::test_load_categories_from_yaml`
3. `tests/test_models.py::test_raw_contributor_default_values`
4. `tests/test_models.py::test_contribution_data_serialization`

### ✅ Decisiones Técnicas Definidas
- ADR 001: Determinismo numérico (redondeo a 2 decimales)
- ADR 002: Esquema YAML flexible con validación Pydantic

## Preguntas para tu Aprobación (ISSUE-01 Solo)

1. ¿Aprobas que ISSUE-01 **EXCLUSIVAMENTE** incluya pyproject, config schema y modelos Pydantic?
2. ¿Estás de acuerdo con los 9 modelos definidos en `models.py`?
3. ¿El esquema YAML (5 categorías + bots) es correcto para tu uso?

**Siguiente paso tras aprobación:**
- Crear `config/categories_and_bots.yaml` con las 5 categorías y bots
- Implementar `pyproject.toml` en `src/repo_contrib/`
- Escribir tests failing (`test_models.py`, `test_config.py`)
- Implementar modelos Pydantic v2 siguiendo TDD
```

## 2. Contratos Pydantic (v2+) y Estructuras de Datos

### `contracts/author.py` - GitHubAuthor

```python
from pydantic import BaseModel, EmailStr, Field

class GitHubAuthor(BaseModel):
    username: str                      # "octocat" o nombre detectado
    name: str | None                   # Nombre real (si está disponible)
    email: str | None                  # Email asociado al commit
    events_count: int = 0              # Contador inicial de eventos
    categories: dict[str, int] = Field(default_factory=lambda: {
        "frontend": 0,
        "backend": 0,
        "conexiones_api_servidores": 0,
        "limpieza_datos": 0,
        "ml_ia_automatizaciones": 0
    })  # Contadores por categoría (inicializado a 0)
    
    def to_report_text(self) -> str:    # Método para generar texto de reporte
        ...
```

### `contracts/events.py` - GitEvent + CommitEvent + PullRequestEvent

```python
from pydantic import BaseModel, Field
from enum import Enum

class EventType(Enum):
    COMMIT = "commit"
    PR = "pull_request"

class GitEvent(BaseModel):
    sha: str                           # Short SHA del commit (7 caracteres)
    type: EventType                    # "commit" o "pull_request"
    author_ref: str                    # Referencia al autor (usuario o email)
    timestamp: str                     # ISO timestamp del evento
    changed_files: list[str]           # Lista de archivos tocados
    
    @property
    def event_type_name(self) -> str:  # Propiedad para JSON/YAML
        return self.type.value

class CommitEvent(GitEvent):
    type: EventType = EventType.COMMIT
    changes_added: int = 0             # Bytes o líneas añadidas
    changes_removed: int = 0           # Bytes o líneas eliminadas
    
class PullRequestEvent(GitEvent):
    type: EventType = EventType.PR
    merged_at: str | None              # Timestamp de merge si se fusionó
    title: str                         # Título del PR
    files_changed: list[str]           # Archivos modificados por el PR
```

### `contracts/config.py` - Configuración YAML y Carga Dinámica

```python
from pydantic import BaseModel, Field
from typing import Any

class CategorySchema(BaseModel):
    name: str                         # "frontend", "backend", etc.
    description: str                  # Descripción humana legible
    weight_multiplier: float = 1.0    # Multiplicador de peso por categoría
    
class BotConfig(BaseModel):
    username: str                     # Username del bot/IA (ej: "dependabot")
    is_bot: bool = True               # Para excluirlo de los cálculos humanos

class ConfigLoader(BaseModel):
    categories: list[CategorySchema]  # Lista de categorías personalizable
    bots: list[BotConfig]             # Lista de bots a excluir
    
    @staticmethod
    def load_from_yaml(path: str) -> 'ConfigLoader':
        ...
```

## 3. Flujo de Trabajo y Algoritmos Deterministas

### Parsing Git (subprocess con lista de args)

```python
import subprocess

def get_commits(repo_path: str, owner: str, username_filter: str | None = None):
    """
    Extraer commits de un repo usando git log.
    
    Args:
        repo_path: Ruta absoluta al clone local
        owner: Usuario propietario del repo (ej: "octocat")
        username_filter: Opcional. Filtrar commits de usuario específico
    
    Returns:
        list[dict] con commit.sha, author.name, author.email, timestamp, changed_files
    """
    cmd = [
        "git", "-C", repo_path, "log", "--format=%H|%an|%ae|%ad","--date=iso"
    ]
    if username_filter:
        cmd.append(f"--author={username_filter}")
    
    result = subprocess.run(
        cmd, capture_output=True, text=True, check=False
    )
    
    commits = []
    for line in result.stdout.splitlines()[1:]:  # Saltar cabecera de Git
        parts = line.split("|")
        if len(parts) == 4:
            sha, name, email, timestamp = parts
            changed_files = get_changed_files(repo_path, sha)
            commits.append({
                "sha": sha[:7],
                "type": "commit",
                "author_ref": email or name,
                "timestamp": timestamp,
                "changed_files": changed_files,
            })
    return commits
```

### Cálculo de Porcentajes (Determinista, sin IA)

```python
def calculate_contributions(authors: list[GitHubAuthor], events: list[GitEvent]) -> dict[str, float]:
    """
    Calcular porcentaje total del proyecto por autor.
    
    Algoritmo:
    1. Sumar todos los bytes/lines changed para cada evento.
    2. Agregar totales por author_ref a GitHubAuthor.categories (todos).
    3. Normalizar: percentage = (author.total / grand_total) * 100
    
    Retorno:
        { "octocat": 75.23, "otheruser": 24.77 }
    """
    # Sumar eventos por author_ref
    totals = {}
    for event in events:
        key = event.author_ref
        if key not in totals:
            totals[key] = {"frontend": 0, "backend": 0, ...}
        for file in event.changed_files:
            # Clases simples para categorizar (simplificado en implementación real)
            category = categorize_file(file)
            if category not in totals[key]:
                totals[key][category] = 0
            totals[key][category] += get_file_change_size(repo_path, event.sha, file)
    
    # Normalizar
    grand_total = sum(totals.values())
    percentages = {}
    for author_ref, counts in totals.items():
        percentage = round(sum(counts.values()) / grand_total * 100, 2)
        percentages[author_ref] = percentage
    
    return percentages
```

### Categorización de Archivos (Reglas Simples + LLM opcional para edge cases)

```python
def categorize_file(filepath: str) -> str | None:
    """
    Categorizar archivo por extensión/patrones conocidos.
    
    Reglas deterministas (prioridad alta):
    - *.js, *.jsx, *.ts, *.tsx → "frontend"
    - Go/Rust/Node backend → "backend"
    - db/, models/, schema* → "conexiones_api_servidores"
    - data_cleaning*, scripts/ → "limpieza_datos"
    - notebooks*, model*.py, inference* → "ml_ia_automatizaciones"
    
    LLM opcional para archivos ambiguos (se llama a Ollama si se activa).
    """
    ext = filepath.split(".")[-1].lower()
    path_lower = filepath.lower()
    
    if ext in ["js", "jsx", "ts", "tsx", "vue", "svelte"]:
        return "frontend"
    if any(x in path_lower for x in ["server", "api", "service"]):
        return "backend"
    # ... resto de reglas
    
    return None  # Dejar que LLM lo decida (opcional)
```

## 4. Especificaciones de la CLI (typer + rich)

### Argumentos y Flags Principales

```python
import typer

app = typer.Typer(help="CLI para analizar contribución en repositorios GitHub")

@app.command()
def analyze(
    repo_urls: list[str],                      # URLs de repositorios GitHub
    model: str = "qwen3.5:9b",                 # Modelo de Ollama local
    output_pdf: str = "contribucion_report.pdf" # Output PDF
):
    """
    Analizar repositorios y generar informe.
    
    Flujo:
    1. Clonar repositorios (git clone)
    2. Extraer commits y PRs (git log + gh pr view)
    3. Calcular porcentajes deterministas
    4. Pedir nombres asignados interactivamente (typer.prompt)
    5. Generar PDF con fpdf2
    
    Salida:
        Archivo PDF en `output_pdf`
    """
```

### Tabla de Resumen (rich Table)

```python
from rich.table import Table

def print_contrib_table(authors: list[GitHubAuthor], percentages: dict[str, float]):
    """Generar tabla resumen con rich."""
    table = Table(title="Contribución por Autor")
    table.add_column("Autor", style="cyan")
    table.add_column("% Total", justify="right")
    
    for author in authors:
        pct = percentages.get(author.username, 0)
        table.add_row(author.name or author.username, f"{pct:.2f}%")
    
    rich.print(table)
```

## 5. Flujo de Pruebas TDD (Primer Failing Test)

### Fase 1: CLI Básico y Parsing de Args

**Test failing:** `tests/test_cli.py::test_analyze_command_requires_repo_url`

```python
from typer.testing import CliRunner
from src.cli import app

def test_analyze_command_requires_repo_url():
    """Verificar que analyze() requiere al menos una URL."""
    runner = CliRunner()
    result = runner.invoke(app, ["analyze"])  # Sin args → error esperado
    assert result.exit_code != 0              # Debe fallar con error de arg
    
def test_analyze_command_parses_urls():
    """Verificar parsing correcto de URLs (respx mock)."""
    from src.github_api import clone_repos
    
    runner = CliRunner()
    with respx.mock:
        # Mock de git clone (simulado)
        result = runner.invoke(app, ["analyze", "https://github.com/octocat/Hello-World.git"])
    # Verificar que el repositorio se clonó correctamente
```

### Fase 2: Modelos Pydantic y Validación

**Test failing:** `tests/test_models.py::test_github_author_serialization`

```python
from contracts.author import GitHubAuthor

def test_github_author_serialization():
    """Verificar que GitHubAuthor se serializa correctamente."""
    author = GitHubAuthor(
        username="octocat",
        name="Octocat",
        email="octocat@github.com",
        events_count=0,
        categories={"frontend": 10, "backend": 5}
    )
    
    serialized = author.model_dump_json()
    assert '"username": "octocat"' in serialized
```

### Fase 3: Parsing Git (subprocess Mock)

**Test failing:** `tests/test_git_parser.py::test_get_commits_empty_repo`

```python
from src.git_parser import get_commits
import tempfile
import subprocess

def test_get_commits_empty_repo():
    """Verificar que un repo vacío retorna lista vacía."""
    with tempfile.TemporaryDirectory() as tmpdir:
        # Inicializar git repo vacío
        subprocess.run(["git", "-C", tmpdir, "init"], check=True)
        
        commits = get_commits(tmpdir, "octocat")
        assert commits == []
```

## 6. Reglas de Determinismo y Calidad

### `contracts/determinism.py` (ADR-like inline)

```python
def round_percentage(value: float, decimals: int = 2) -> float:
    """Redondeo consistente para porcentajes (evita floating point errors)."""
    return round(float(format(value, f'.{decimals}f')), decimals)

# Ejemplo: round_percentage(75.2345678, 2) → 75.23
```

### `tests/conftest.py` - Fixtures Principales

```python
import respx
from httpx import AsyncClient

@pytest.fixture
def mocked_git_clone():
    """Mock de git clone exitoso."""
    with respx.mock:
        yield True  # Simula éxito en operaciones de red

@pytest.fixture
def sample_authors():
    """Autoría de prueba para tests."""
    return [
        GitHubAuthor(username="octocat", name="Sauli", email="octocat@github.com"),
        GitHubAuthor(username="johndoe", name="John Doe", email="john@doe.com"),
    ]
```

## 7. Estructura de Pruebas de Aceptación (`.sdd/specs/ISSUE-01-tests.md`)

### Test Suite Específico del ISSUE-01

```markdown
# Tests de Aceptación - ISSUE-01

## TDD Flow: Failing → Implement → Passing

### 1. CLI Basic Commands
- `test_cli_help()` → Muestra help de typer
- `test_cli_analyze_single_repo()` → Clona un solo repo y genera informe
- `test_cli_analyze_multiple_repos()` → Maneja múltiples repos en paralelo

### 2. Pydantic Validation Tests
- `test_github_author_default_values()` → Verifica campos con default
- `test_commit_event_schema()` → Valida CommitEvent schema
- `test_pull_request_event_schema()` → Valida PullRequestEvent schema

### 3. Git Parser Integration
- `test_parse_git_log_empty_repo()` → Repo sin commits → lista vacía
- `test_parse_git_log_with_commits()` → Repo con commits → lista con datos
- `test_parse_changed_files()` → Archfiles tocados correctamente extraídos

### 4. Contribution Calculation Tests
- `test_calculate_percentages_simple()` → Casos simples: 1 autor, 1 evento
- `test_calculate_percentages_multiple_authors()` → Múltiples autores
- `test_exclude_bots_from_calculation()` → Bots no se incluyen en total

### 5. PDF Generation Tests (fpdf2 Mock)
- `test_generate_pdf_basic()` → Genera PDF con estructura básica
- `test_generate_pdf_with_table()` → Incluye tabla de contribuciones
```

## 8. Cronograma de Implementación por Fase

| Fase | Descripción | Archivos a Crear | Tests Failing Primero |
|------|-------------|------------------|------------------------|
| **Fase 1** | CLI básico + parsing args | `src/__init__.py`, `src/cli.py` | `tests/test_cli.py::test_analyze_command_requires_repo_url` |
| **Fase 2** | Contratos Pydantic v2 | `contracts/author.py`, `contracts/events.py` | `tests/test_models.py::test_github_author_serialization` |
| **Fase 3** | Config loader YAML | `config_loader.py` (reusar `contracts/config.py`) | `tests/test_config_loader.py::test_load_from_yaml` |
| **Fase 4** | Git parsing integration | `git_parser.py` | `tests/test_git_parser.py::test_get_commits_empty_repo` |
| **Fase 5** | Cálculo de porcentajes | `contributor_calculator.py` (nuevo) | `tests/test_contributor_calculator.py::test_calculate_percentages_simple` |
| **Fase 6** | PDF generation integration | `pdf_generator.py` (nuevo) | `tests/test_pdf_generator.py::test_generate_pdf_basic` |
| **Fase 7** | Integration tests + acceptance | — | Tests de `.sdd/specs/ISSUE-01-tests.md` |

## 9. Decisiones Técnicas Pendientes (ADR Candidates)

### ADR 001: Determinismo Numérico

```markdown
# ADR 001: Reglas de Determinismo para Porcentajes

## Problema
Python tiene errores de floating point que pueden hacer que porcentajes no sumen exactamente 100%.

## Solución
- Redondear siempre a 2 decimales con `round()`.
- Usar `Decimal` solo si se requiere precisión extrema.
- Suma de porcentajes: verificar que la suma total esté en [99.95%, 100.05%].

## Ejemplo
```python
from decimal import Decimal

def safe_sum(percentages: list[float]) -> float:
    total = sum(Decimal(str(p)) for p in percentages)
    return float(format(total, '.2f'))  # Evita floating point drift
```
```

### ADR 002: Estrategia de Parsing Git Local

```markdown
# ADR 002: Parsing Git sin API remota

## Problema
Git APIs de GitHub tienen rate-limits y requieren autenticación.

## Solución
- Usar `git clone` local + `git log` + `git show --stat` para extraer datos.
- Subprocess con lista de args (nunca `shell=True`) para evitar vulnerabilidades en Windows.
- Filtrar por usuario con `--author=username`.

## Ejemplo
```python
result = subprocess.run([
    "git", "-C", repo_path, "log", 
    "--format=%H|%an|%ae|%ad", "--date=iso"
], capture_output=True, text=True)
```
```

## Resumen del Plan para Aprobación

1. **Estructura de archivos definida:** `src/`, `contracts/`, `tests/` con máximo 4–5 archivos por fase.
2. **Contratos Pydantic v2 aprobados:** `GitHubAuthor`, `GitEvent`, `CommitEvent`, `PullRequestEvent`.
3. **Flujo TDD aprobado:** Tests failing primero, implementación mínima, verificación `pytest + ruff`.
4. **Algoritmos deterministas definidos:** Redondeo a 2 decimales, exclusión de bots, cálculo por categoría.
5. **CLI estructura aprobada:** `typer` app con args `[analyze <repo_urls...>]`.

**Preguntas para tu aprobación:**
1. ¿Aprobas la estructura de archivos propuesta (`src/`, `contracts/`, `tests/`)?
2. ¿Estás de acuerdo con los modelos Pydantic definidos en el plan?
3. ¿El cronograma por fases (7 fases) es correcto o prefieres ajustar el orden?

**Siguiente paso tras aprobación:**
- Ejecutar `python -m uv sync` si no está sincronizado.
- Implementar Fase 1: CLI básico y parsing args con tests failing primero.
