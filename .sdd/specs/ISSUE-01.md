# ISSUE-01: Core, Contratos Pydantic y Reglas YAML

## Resumen
Definir los contratos de datos Pydantic v2, la configuración YAML editable para categorías y bots, el modelo base de contribuidor y la creación de `pyproject.toml`. Este issue establece las reglas deterministas de atribución y exclusión de autores automatizados que se usarán en todos los cálculos posteriores.

## Artefacto Obligatorio: pyproject.toml
El proyecto debe generar este archivo antes de cualquier lógica de negocio, garantizando dependencias correctas para `pytest` y `ruff`:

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

## Objetivo

## Objetivo
Crear un núcleo reutilizable con:
- Modelos Pydantic v2 para datos estructurados (commits, PRs, eventos)
- Schema YAML editable para definir categorías técnicas y lista de bots/IA excluidos
- Clases base que validen autores contra la lista de automatizados

## Entradas
- Lista de URLs GitHub (1 o más en `--url`)
- Token GitHub opcional (`--github-token`)
- Modelo Ollama (`--model qwen3.5:9b` por defecto)
- Archivo `.sdd/config.yml` opcional con:
  - `categories`: lista de las 5 categorías técnicas definidas
  - `excluded_authors`: lista literal de autores bots/IA (Claude, Copilot, Dependabot, etc.)

## Salidas
- Objetos Pydantic tipados en memoria para todos los eventos extraídos
- Configuración cargada desde YAML con validación estricta
- Estructura de datos lista para ser agrupada por autor y calculada

## Comportamiento Determinista

### Atribución
1. Para cada commit/PR/push:
   - Extraer `author_name` y `author_email` del metadata Git local (`git log --format=fuller`)
   - Validar que el autor no esté en la lista excluida (ver Sección 3)
2. Si un nombre coincide con un bot/IA conocido → **excluir** de todos los cálculos

### Exclusión de Autores Automatizados (Estricta)
Autores excluidos por defecto:
- `dependabot[bot]`
- `renovate[bot]`
- `github-actions[bot]`
- `pre-commit-ci[bot]`
- `semantic-releaser[bot]`
- `fossa-bot`
- `snyk-bot`
- `claude-*` (todo autor con "claude" en el nombre)
- `copilot-*` (todo autor con "copilot" en el nombre)
- `dependabot`
- `renovate`
- `github-actions`
- `pre-commit-ci`

Cualquier autor que no esté en esta lista o en `.sdd/config.yml` se considera **humano**.

### Cálculo de Métricas (Determinista, sin IA)
- Contar eventos por autor humano usando Python puro
- Sumar bytes/líneas modificados por evento (`git diff --shortstat`)
- Calcular porcentajes como: `(total_authors / sum(all_authors)) * 100`
- **Nunca** delegar cálculos numéricos al LLM

## Archivos de Implementación

### contracts.py (Contratos Pydantic v2)
```python
from pydantic import BaseModel, Field, field_validator
from typing import List, Optional, Dict, Any
from datetime import datetime
import re

# Regex para detectar bots/IA en nombres de autor
BOT_PATTERNS = [
    r"dependabot",
    r"renovate",
    r"github-actions",
    r"pre-commit-ci",
    r"snyk",
    r"fossa",
    r"claude.*bot|copilot.*bot",
]

class GitHubAuthor(BaseModel):
    """Metadatos de un autor humano (no-bot)."""
    name: str = Field(..., min_length=1)
    email: Optional[str] = None  # git config user.email
    username: Optional[str] = None  # github display name de PR
    excluded_by_pattern: bool = Field(default=False, repr=False)
    
    @field_validator('name')
    @classmethod
    def validate_not_bot(cls, v: str) -> str:
        if v is None or not v.strip():
            raise ValueError("El nombre del autor no puede estar vacío.")
        
        # Convertir a minúsculas para comparación
        name_lower = v.lower().strip()
        
        for pattern in BOT_PATTERNS:
            if re.search(pattern, name_lower, re.IGNORECASE):
                return ""  # Devolver string vacío = excluido por patrón
        
        return v
    
    class Config:
        arbitrary_types_allowed = True
```

### models.py (Modelos principales)
```python
from pydantic import BaseModel, Field
from typing import List, Optional, Dict
from datetime import datetime
from contracts import GitHubAuthor

class GitEvent(BaseModel):
    """Representación de un evento Git (commit, PR o push)."""
    sha: str = Field(..., min_length=7, max_length=40)
    author: GitHubAuthor  # Ya validado como no-bot
    date: datetime
    message: str  # commit message abreviado
    repo_slug: str  # ej: "example/repo-one"
    
    touched_files: List[str] = Field(default_factory=list)
    file_changes: List[Dict[str, Any]] = Field(default_factory=list)
    
    # Métodos para bytes/líneas
    def add_lines(self, lines_delta: int) -> None:
        """Añadir cambio de líneas al evento."""
        self.file_changes.append({
            "type": "add" if lines_delta >= 0 else "modify",
            "lines": abs(lines_delta),
            "bytes": abs(lines_delta * 12),  # Promedio conservador por línea
        })
    
    def total_bytes(self) -> int:
        """Devolver bytes totales modificados en este evento."""
        return sum(f["bytes"] for f in self.file_changes)
    
    def total_lines(self) -> int:
        """Devolver líneas totales modificadas en este evento."""
        return sum(f["lines"] for f in self.file_changes)

class CommitEvent(GitEvent):
    """Commit individual."""
    @field_validator('date')
    @classmethod
    def parse_iso_date(cls, v: str) -> datetime:
        if isinstance(v, datetime):
            return v
        from datetime import datetime as dt
        try:
            return dt.fromisoformat(v.replace('Z', '+00:00'))
        except ValueError:
            # Fallback para formatos Git comunes
            pass
        return v
    
class PullRequestEvent(GitEvent):
    """Pull Request completo."""
    number: int
    title: str
    state: str  # opened, closed, merged
    merge_commit_sha: Optional[str] = None
```

### config_schema.py (YAML editable)
```python
from pydantic import BaseModel, Field
from typing import List, Optional, Literal
import yaml
from pathlib import Path

class CategoryConfig(BaseModel):
    """Categoría técnica con ponderación opcional."""
    name: str = Field(..., pattern="^[a-z_]+$", min_length=1, max_length=50)
    aliases: List[str] = Field(default_factory=list)  # Sinonimos para mapeo
    weight: float = Field(default=1.0, ge=0.0, le=1.0)  # Ponderación opcional

class BotConfig(BaseModel):
    """Configuración de un autor bot/IA a excluir."""
    name: str = Field(..., min_length=1)
    pattern: Optional[str] = None  # Regex si el nombre es literal
    
    @property
    def regex(self) -> str:
        if self.pattern:
            return rf"^{re.escape(self.name)}$"
        else:
            return re.escape(self.name)

class CategorySchema(BaseModel):
    """Esquema de configuración completa."""
    version: Literal["1.0"] = "1.0"
    categories: List[CategoryConfig] = Field(
        default_factory=lambda: [
            CategoryConfig(name="frontend", aliases=["ui", "css", "html"]),
            CategoryConfig(name="backend", aliases=["api", "database", "server"]),
            CategoryConfig(name="conexiones_api_servidores", aliases=["api-integrations", "webhooks"]),
            CategoryConfig(name="limpieza_datos", aliases=["data-cleaning", "bugfixes"]),
            CategoryConfig(name="ml_ia_automatizaciones", aliases=["automation", "scripts"]),
        ],
    )
    excluded_authors: List[BotConfig] = Field(
        default_factory=lambda: [
            BotConfig(name="dependabot[bot]"),
            BotConfig(name="renovate[bot]"),
            BotConfig(name="github-actions[bot]"),
            BotConfig(name="pre-commit-ci[bot]"),
            BotConfig(name="snyk-bot"),
            BotConfig(name="fossa-bot"),
        ],
    )
    
    def get_human_authors(self) -> List[str]:
        """Devolver nombres de autores no-excluidos como lista."""
        regexes = [author.regex for author in self.excluded_authors]
        return [name for name in ["frontend", "backend", "conexiones_api_servidores", 
                                    "limpieza_datos", "ml_ia_automatizaciones"] if not any(re.search(r, name) for r in regexes)]

class ConfigLoader(BaseModel):
    """Cargador de configuración YAML."""
    @classmethod
    def from_path(cls, path: Path) -> "CategorySchema":
        content = yaml.safe_load(path.read_text())
        return cls.model_validate(content)
    
    @classmethod
    def default_path(cls) -> Path:
        return Path(".sdd/config.yml")

# Ejemplo de archivo YAML por defecto (para referencia humana)
DEFAULT_CONFIG_YAML = """
version: "1.0"
categories:
  - name: frontend
    aliases: [ui, css, html]
    weight: 1.0
  - name: backend
    aliases: [api, database, server]
    weight: 1.0
  - name: conexiones_api_servidores
    aliases: [api-integrations, webhooks]
    weight: 1.0
  - name: limpieza_datos
    aliases: [data-cleaning, bugfixes]
    weight: 1.0
  - name: ml_ia_automatizaciones
    aliases: [automation, scripts]
    weight: 1.0
excluded_authors:
  - name: dependabot[bot]
  - name: renovate[bot]
  - name: github-actions[bot]
  - name: pre-commit-ci[bot]
  - name: snyk-bot
  - name: fossa-bot
"""

# Factory para crear instancias
ConfigFactory = type(
    "ConfigFactory",
    (object,),
    {
        "from_path": classmethod(from_path),
        "from_yaml_string": classmethod(lambda cls, yaml_str: cls.model_validate(yaml.safe_load(yaml_str))),
        "default_config": classmethod(lambda cls: CategorySchema.model_validate(yaml.safe_load(DEFAULT_CONFIG_YAML))),
    }
)
