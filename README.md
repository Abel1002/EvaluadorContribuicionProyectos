# repo-contrib-pdf

CLI interactiva 100% local (Windows/Linux/macOS) que analiza repositorios de GitHub
y genera un informe PDF de contribución de trabajo.

## Qué hace

1. Clona (o actualiza) cada repositorio en una caché local.
2. Extrae commits, PRs y eventos push, excluyendo merges, lockfiles, binarios,
   `node_modules/` y `.venv/`.
3. Atribuye cada evento a su autor y detecta bots/IA (Claude, Copilot, Dependabot, etc.).
4. Pide interactivamente el nombre real asignado de cada contribuidor humano y el nombre del grupo.
5. Calcula de forma determinista los porcentajes (Python puro, nunca el LLM).
6. Redacta con Ollama local una narrativa por persona usando solo su nombre asignado.
7. Genera el PDF `analisis_contribucion_<slug_grupo>_YYYYMMDD_HHMMSS.pdf`.

### Cálculo

- **Sección 1 (global):** 70 % líneas añadidas/eliminadas + 30 % actividad
  (PRs si existen; si no, commits). Los bots aparecen etiquetados `[IA/Bot]`.
- **Sección 2 (categorías):** solo humanos, normalizados al 100 % por categoría,
  sobre las 5 categorías: `frontend`, `backend`, `conexiones_api_servidores`,
  `limpieza_datos`, `ml_ia_automatizaciones`.

## Requisitos

- Windows 10/11, PowerShell.
- Python 3.12+ (el sistema puede tener 3.11; uv crea el entorno 3.12+ por su cuenta si hace falta).
- Git instalado y en el PATH.
- Ollama en ejecución (`ollama serve`) con el modelo descargado (`ollama pull qwen3.5:9b`).
- (Opcional) `GITHUB_TOKEN` para repos privados o para evitar límites de la API de GitHub.

## Instalación (PowerShell)

`uv` no está en el PATH en este entorno; se invoca como módulo de Python:

```powershell
python -m pip install uv
python -m uv sync --all-extras
```

## Uso (PowerShell)

Analizar uno o varios repositorios:

```powershell
python -m uv run --project . repo-contrib analyze https://github.com/OWNER/REPO.git --model qwen3.5:9b --out .\informes
```

Varios repositorios en la misma ejecución:

```powershell
python -m uv run --project . repo-contrib analyze https://github.com/OWNER/REPO1.git https://github.com/OWNER/REPO2.git --out .\informes
```

Ocultar bots/IA en la Sección 1:

```powershell
python -m uv run --project . repo-contrib analyze https://github.com/OWNER/REPO.git --out .\informes --hide-bots
```

Ayuda completa:

```powershell
python -m uv run --project . repo-contrib analyze --help
```

### Interacción

- Por cada autor humano detectado, escribe su **nombre real asignado**.
  Si varios alias son la misma persona, asígnales el mismo nombre (se fusionan).
- `ignorar`: excluye ese contribuidor de todos los cálculos y del informe.
- `batch`: asigna varios a la vez con el formato `alias=Nombre; alias2=Nombre2`.
- El nombre del grupo se pide una sola vez.

## Tests y calidad

```powershell
python -m uv run --project . pytest
python -m uv run --project . ruff check .
```

## Estructura

```text
repo-contrib-pdf/
├── .sdd/                              # PRD, specs y ADR (SDD)
├── config/categories_and_bots.yaml    # Única fuente editable de categorías y bots
├── src/repo_contrib/
│   ├── cli.py                         # Entrypoint repo-contrib (typer + rich)
│   ├── pdf_generator.py               # Informe PDF UTF-8 con fpdf2
│   ├── ollama_client.py               # Narrativa local vía Ollama + sanitizador
│   ├── percentage_engine.py           # Cálculo determinista de Secciones 1 y 2
│   ├── classifier.py                  # Clasificación en las 5 categorías
│   ├── identity.py                    # Fusión de alias por nombre asignado
│   ├── ingest.py / git_local.py       # Ingesta Git local
│   ├── github_api.py                  # Cliente httpx de GitHub (rate-limit y reintentos)
│   └── models.py / config.py          # Contratos Pydantic y cargador YAML
└── tests/                             # pytest + respx (incluye E2E de la CLI)
```

## Notas

- Toda la IA es local: solo `http://localhost:11434`. No hay APIs de IA en la nube.
- Git se invoca con `subprocess` y listas de argumentos (nunca `shell=True`).
- Si Ollama no responde en 120 s, la narrativa usa un texto de respaldo y el informe se genera igualmente.
