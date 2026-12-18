# Contribución - repo-contrib-pdf

CLI para analizar contribuciones de repositorios de GitHub y generar reportes PDF.

## Descripción

Herramienta 100% local que:

1. Clona uno o varios repositorios de GitHub
2. Extrae commits y atribuye el trabajo a los autores humanos (excluyendo bots/IA)
3. Calcula porcentajes deterministas de contribución por autor
4. Genera reportes PDF con análisis cualitativo usando LLM local (Ollama)

## Instalación

```bash
# Instalar uv si no está disponible (uv no está en PATH)
python -m pip install uv

# Sincronizar dependencias del proyecto (incluidas las extras de desarrollo)
python -m uv sync --all-extras
```

## Uso

```bash
# Análisis de un repositorio
python -m uv run --project . contrib analysis \
    https://github.com/user/repo1.git

# Análisis con modelo personalizado
python -m uv run --project . contrib analysis \
    --model qwen3.5:9b \
    https://github.com/user/repo1.git \
    https://github.com/user/repo2.git
```

> El entrypoint `contrib` (`[project.scripts]`) y el módulo `main.py` se
> implementan en ISSUE-05. Hasta entonces el paquete `src/repo_contrib/` expone
> los contratos y el cargador de configuración de ISSUE-01.

## Requisitos

- Python 3.12+
- uv (gestionado con `python -m uv`)
- Ollama en `http://localhost:11434` con modelo cargado
- Git instalado en el sistema

## Estructura de archivos

```text
repo-contrib-pdf/
├── .sdd/                        # Especificaciones y decisiones técnicas
│   ├── specs/                   # Contratos SDD (ISSUE-01..ISSUE-05)
│   ├── adr/                     # ADR-001, ADR-002 y ADR-003
│   └── prd.md                   # Documento de producto
├── config/
│   └── categories_and_bots.yaml # Única fuente editable: categorías y bots
├── src/
│   └── repo_contrib/
│       ├── __init__.py          # Metadatos del paquete
│       ├── models.py            # 9 modelos Pydantic v2
│       └── config.py            # Cargador YAML validado (CategorySchema, BotConfig, ConfigLoader)
├── tests/
│   ├── __init__.py
│   ├── conftest.py              # Fixtures compartidas
│   ├── test_models.py           # Tests de contratos Pydantic v2
│   └── test_config.py           # Tests de carga YAML y detección de bots
├── pyproject.toml               # Configuración del proyecto
└── README.md                    # Este archivo
```

## Flujo de trabajo

1. Proporcionar URL(s) de repositorio GitHub
2. Clonar y analizar commits
3. Atribuir contribución a autores humanos (excluyendo bots/IA)
4. Calcular porcentajes deterministas
5. Pedir nombres reales interactivamente
6. Generar análisis cualitativo con Ollama
7. Exportar reportes PDF

## Notas técnicas

- **IA local**: Todos los prompts de IA usan Ollama en `http://localhost:11434`
- **Cálculos deterministas**: Los porcentajes se calculan 100% en Python, no con LLM
- **Subprocess seguro**: Git commands siempre con listas de argumentos (nunca shell=True)
- **PDF UTF-8**: Usando `fpdf2` para soportar caracteres Unicode
- **TDD estricto**: Tests primero (deben fallar), luego implementación mínima
- **uv**: Se invoca siempre como `python -m uv` (no está en PATH)

## Licencia

Propietario - Uso interno.
