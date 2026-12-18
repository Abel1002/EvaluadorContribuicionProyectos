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
6. Redacta una narrativa por persona usando solo su nombre asignado, con el proveedor LLM
   elegido: Ollama local (por defecto), `claude-cli` o `anthropic` (ver [Proveedor LLM](#proveedor-llm)).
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
  Es el proveedor por defecto.
- (Opcional) Claude Code instalado y con sesión iniciada (`claude`) para `--provider claude-cli`.
- (Opcional) `ANTHROPIC_API_KEY` en el entorno para `--provider anthropic`.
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

### Proveedor LLM

La narrativa cualitativa se elige con `--provider` (o con el bloque `llm:` de
`config/categories_and_bots.yaml`). Precedencia: `--provider` > YAML > `ollama`.

| Proveedor    | Qué usa                                              | Modelo por defecto |
|--------------|------------------------------------------------------|--------------------|
| `ollama`     | Ollama local en `http://localhost:11434` (por defecto) | `qwen3.5:9b`     |
| `claude-cli` | `claude -p` con tu suscripción local de Claude Code   | `sonnet`           |
| `anthropic`  | API de Anthropic con `ANTHROPIC_API_KEY`              | `claude-sonnet-5-5`|

**Ejemplo con Ollama local (explícito):**

```powershell
python -m uv run --project . repo-contrib analyze https://github.com/OWNER/REPO.git --provider ollama --model qwen3.5:9b --out .\informes
```

**Ejemplo con Claude Code (`claude-cli`):** si no pasas `--model`, se usa `sonnet`
(`llm.claude_model`). Requiere que `claude` esté instalado y en el PATH.

```powershell
python -m uv run --project . repo-contrib analyze https://github.com/OWNER/REPO.git --provider claude-cli --out .\informes
```

Para otro modelo de Claude Code, pásalo con `--model`, por ejemplo `--model opus`.

> **Aviso de privacidad:** `claude-cli` y `anthropic` envían el prompt a un servicio
> en la nube. El prompt ya va saneado (solo nombres asignados, conteos de líneas por
> categoría; sin usernames, emails, alias crudos ni porcentajes). Por eso solo se
> usan si los eliges explícitamente.

Si el proveedor falla (no instalado, timeout, sin clave o error HTTP), la narrativa de
esa persona usa un texto de respaldo y el PDF se genera igualmente; el aviso se
muestra en la terminal.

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
│   ├── llm_providers.py              # Proveedores LLM (ollama / claude-cli / anthropic) + sanitizador
│   ├── ollama_client.py               # Compatibilidad: LocalNarrativeGenerator (Ollama)
│   ├── percentage_engine.py           # Cálculo determinista de Secciones 1 y 2
│   ├── classifier.py                  # Clasificación en las 5 categorías
│   ├── identity.py                    # Fusión de alias por nombre asignado
│   ├── ingest.py / git_local.py       # Ingesta Git local
│   ├── github_api.py                  # Cliente httpx de GitHub (rate-limit y reintentos)
│   └── models.py / config.py          # Contratos Pydantic y cargador YAML
└── tests/                             # pytest + respx (incluye E2E de la CLI)
```

## Notas

- Por defecto toda la IA es local (`http://localhost:11434`). `claude-cli` y `anthropic`
  son opcionales, solo con elección explícita, y envían el prompt saneado a la nube.
- Los porcentajes se calculan siempre en Python; ningún proveedor los calcula.
- Git se invoca con `subprocess` y listas de argumentos (nunca `shell=True`).
- Si el proveedor LLM no responde en `llm.timeout_seconds` (120 s por defecto, o `--ollama-timeout`), la narrativa usa un texto de respaldo y el informe se genera igualmente.
