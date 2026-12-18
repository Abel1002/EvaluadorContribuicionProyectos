# Core Specification: contrib-analysis CLI

## Summary

The `contrib-analysis` CLI reads one or multiple GitHub repository URLs, clones each repo locally, extracts commit/PR/push events with author attribution, groups events by contributor, calculates contribution percentages (overall and by technical category), prompts for real names and group name, then generates a PDF report. The entire analysis is deterministic in Python; the LLM only writes qualitative descriptions using assigned real names.

## User-Visible Behaviour

### Command Line Interface

The CLI accepts one or more GitHub repository URLs as positional arguments:

```bash
python -m uv run --project . contrib analysis \
  repo1_url \
  repo2_url ... [options]
```

**Positional Arguments:**

- One or more GitHub repository URLs (e.g., `https://github.com/user/repo`)

**Options:**

- `--model <model>`: LLM model name for Ollama analysis (default: `qwen3.5:9b`)
- `--categories-file <path>`: Path to YAML file with category/bot configuration (default: `.sdd/categ.yaml`)
- `--verbose`: Enable debug output
- `--quiet`: Suppress non-essential output

### Input Format

| Parameter | Type | Description | Required |
|-----------|------|-------------|----------|
| URLs | list[str] | GitHub repository URLs to analyze | Yes (≥1) |

### Output Artifacts

After processing all repositories:

1. **Per-repo analysis directory**: Created under `.sdd/data/` with per-event and per-contributor data.
2. **PDF Report**: Generated at the specified path or default location, containing:
   - Title: `Análisis contribución de trabajo (<group_name>)`
   - Subtitle: `(<comma-separated real names of contributors>)`
   - Per-contributor contribution percentages (overall and by category)
   - Qualitative analysis written by Ollama using assigned real names
3. **Interactive prompts**: 
   - After repo analysis, asks for real names per detected contributor (merging aliases if needed)
   - Asks for the group name once

### Exit Codes

| Code | Meaning |
|------|---------|
| 0 | Success |
| 1 | Usage error / missing arguments |
| 2 | Invalid input (e.g., bad URL, malformed YAML) |
| 3 | LLM service unavailable / model failed |
| 4 | Git operation failed |

## Deterministic Algorithm

### Step 1: Repository Cloning & Event Extraction

For each URL:

```bash
git clone <url> <repo_id>
cd <repo_id>
git log --format="%H|%an|%ae|%ad|%s" --date=iso -n ALL > events.log
git shortlog -sne | sort
gh pr view --json title,body,authorCreatedAt,databaseCommitHistory  # if using GitHub CLI
```

Events extracted per commit/PR:

| Field | Source |
|-------|--------|
| `sha` | git log format %H |
| `author_name` | git log format %an (username) |
| `author_email` | git log format %ae |
| `author_real_name` | **from interactive prompt** |
| `date` | git log format %ad |
| `type` | commit / PR merge |
| `messages` | commit message or PR body |
| `files_changed` | git diff --name-status |
| `changes`: list of `{path, action, bytes_added, bytes_removed}` | calculated from git diff |

### Step 2: Byte/Lines Calculation (Per Event)

For each file change:

```python
stat_diff = subprocess.run(
    ["git", "diff-tree", "--no-commit-id", "--numstat", "<sha>"],
    capture_output=True, text=True
)
# Parse output: lines_added<TAB>lines_removed<TAB>filename
# bytes ≈ sum of (added + removed) * 20 chars (typical line length) if needed
```

### Step 3: Grouping by Author & Percentage Calculation

Aggregate events per author (username, email pair as key):

```python
contributor_events = {}  # {key: [events]}
for event in all_events:
    key = f"{event.author_name}@{event.author_email}"  # unique git identity
    contributor_events.setdefault(key, []).append(event)
```

Per contributor metrics:

- `total_bytes`: sum of changed bytes across all events
- `events_count`: number of commits/PRs
- `categories`: list of category types (frontend, backend, conexiones_api_servidores, limpieza_datos, ml_ia_automatizaciones)

### Step 4: Category Classification (Deterministic Rules)

Categories are assigned based on filename patterns and commit messages (before AI):

| Category | Trigger Patterns |
|----------|------------------|
| `frontend` | `.html`, `.css`, `.js`, `.ts`, `.jsx`, `.tsx`, `.svg`, index.html, *.vue, *.svelte |
| `backend` | `.py`, `.rb`, `.php`, `.go`, `.java`, `.c`, `.cpp`, `docker-compose*.yml`, `Makefile`, `setup.py`, `requirements.txt`, `pom.xml` |
| `conexiones_api_servidores` | `api_*.json`, `*.yaml`, `k8s*`, `nginx*.conf`, `redis*`, `mongodb*`, `.env`, `cors*`, `gateway*.js` |
| `limpieza_datos` | `data/*.csv`, `clean_*.py`, `migrate*.sql`, `schema*.sql`, `fixtures*.json` |
| `ml_ia_automatizaciones` | `model*.json`, `*.onnx`, `*.pt`, `pipeline*.py`, `train*.py`, `infer*`, `agent*.py` |

### Step 5: Qualitative Analysis (LLM)

For each contributor with assigned real name:

```python
system_prompt = """
Eres un analista de contribuciones técnico. Describe el trabajo del autor usando SU NOMBRE ASIGNADO
(y no su username de GitHub). Sé breve, profesional y en español. Usa los datos de commits/PRs
para destacar impacto visible.
"""

user_prompt = f"""
Autor: {real_name}
Eventos: {events_json}
Categorías principales: {top_categories}
Total líneas cambiadas: {total_bytes}
Describe brevemente qué hizo en este repositorio.
"""
```

### Step 6: PDF Report Generation

Using `fpdf2`:

- UTF-8 encoding throughout
- Section 1: Overall percentages (contribution heatmap)
- Section 2: Per-category breakdown per contributor
- Sections 3+: Qualitative analysis per person with assigned name
- Spanish language content

## Configuration Files

### `.sdd/categ.yaml` (Editable by User)

```yaml
# Categories for tech classification
categories:
  - frontend
  - backend
  - conexiones_api_servidores
  - limpieza_datos
  - ml_ia_automatizaciones

# Exclude these bot/IA authors from human attribution
bots:
  - "dependabot[bot]"
  - "renovate-bot"
  - "github-actions[bot]"
  - "pre-commit-ci[bot]"
  - "claudedev[bot]"
  - "copilot"
  - "github copilot"
```

## Edge Cases & Error Handling

| Case | Behavior |
|------|----------|
| No repos given | Exit code 1, usage message |
| Bad URL format | Exit code 2, print error |
| Git clone fails | Skip repo, continue with others |
| Ollama offline | Print warning, skip qualitative analysis |
| Model unavailable | Use empty analysis or fallback text |
| No human events (only bots) | Empty contribution report |
| Contributor merged aliases | Use first assigned real name |

## Dependencies

All dependencies declared in `pyproject.toml`:

- `pydantic>=2.0` - data validation
- `typer` - CLI framework
- `rich` - pretty printing and prompts
- `fpdf2` - PDF generation (UTF-8)
- `httpx` - Ollama API calls with rate limits
- `pyyaml` - YAML config parsing
- `pytest`, `ruff` - testing and linting

## Acceptance Criteria

1. ✅ Given multiple URLs, CLI processes each repo successfully
2. ✅ For each event, author attribution is accurate (git-based)
3. ✅ Byte counts are deterministically calculated per file change
4. ✅ Categories are assigned based on filename patterns before LLM
5. ✅ Interactive prompts correctly merge aliases and prompt for real names
6. ✅ Ollama qualitative analysis uses **only** assigned real names (never usernames)
7. ✅ PDF report includes correct title/subtitle with group name and real names
8. ✅ LLM never computes percentages: all math is Python-only
9. ✅ `pytest` passes; `ruff check .` reports no issues
10. ✅ Git subprocesses use argument lists, never `shell=True`

## File Structure (Initial)

```
repo-contrib-pdf/
  .sdd/
    specs/
      core.md          # This file
    adr/
      tech-decisions.md
    categ.yaml         # Category/bot config
    data/              # Analysis results per run
  src/
    contrib/
      __init__.py
      main.py          # typer CLI entrypoint
      analysis.py      # core analysis logic
      git_ops.py       # git subprocess helpers
      categories.py    # category classification
      llm_analysis.py  # Ollama integration
      pdf_gen.py       # FPDF report generation
```
