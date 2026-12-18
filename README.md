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
# Instalar uv si no está disponible
python -m pip install uv

# Sincronizar dependencias del proyecto
uv sync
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

## Requisitos

- Python 3.12+
- uv (gestionado con `python -m uv`)
- Ollama en `http://localhost:11434` con modelo cargado
- Git instalado en el sistema

## Estructura de archivos

```
repo-contrib-pdf/
├── .sdd/                    # Especificaciones y decisiones técnicas
│   ├── specs/               # Contrato SDD aprobado
│   └── adr/                 # Archivos ADR para decisiones clave
├── src/contrib/
│   ├── __init__.py         # Paquete principal
│   ├── categories.py       # Clasificación de categorías
│   ├── git_ops.py          # Operaciones Git (clon, commit metadata)
│   ├── analysis.py         # Lógica de análisis y cálculo de porcentajes
│   ├── pdf_gen.py          # Generación de PDF con fpdf2
│   ├── llm_analysis.py     # Análisis cualitativo vía Ollama
│   └── main.py             # CLI entrypoint con typer
├── tests/
│   ├── test_categories.py  # Tests de clasificación
│   ├── test_git_ops.py     # Tests de operaciones Git
│   ├── test_analysis.py    # Tests de análisis (a agregar)
│   ├── test_pdf.py         # Tests de generación PDF
│   └── test_main_cli.py    # Tests CLI integration
├── pyproject.toml          # Configuración del proyecto
└── README.md               # Este archivo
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

## Licencia

Propietario - Uso interno.
