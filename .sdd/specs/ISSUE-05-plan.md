# ISSUE-05 Plan: CLI Interactiva (`repo-contrib`) + Informe PDF UTF-8 + E2E

**Estado:** `Approved`
**Spec base:** `.sdd/specs/ISSUE-05.md` (esta versión prevalece sobre el borrador antiguo)
**Depende de:** ISSUE-01, ISSUE-02, ISSUE-03, ISSUE-04

---

## 1. Alcance

1. Entry point instalable `repo-contrib` en `pyproject.toml`:
   ```toml
   [project.scripts]
   repo-contrib = "repo_contrib.cli:app"
   ```
2. Comando:
   ```text
   repo-contrib analyze <url1> [url2 ...] --model qwen3.5:9b --out ./informes/ [--hide-bots]
   ```
   Opciones adicionales de testabilidad: `--cache-dir`, `--config`, `--ollama-url`,
   `--ollama-timeout`.
3. Flujo interactivo (typer + rich) por repositorio:
   - Ingiere el repo combinando Git local (ISSUE-02) y GitHub API opcional.
   - Muestra una tabla `rich` con contribuidores detectados (humanos y bots
     etiquetados como `IA/Bot`), incluyendo username/email solo en terminal.
   - Pide el nombre real asignado de cada humano pendiente. Valores especiales:
     - `ignorar`: descarta al contribuidor de todos los cálculos y del informe.
     - `batch`: permite asignar todos los nombres en una sola respuesta con
       formato `alias=Nombre; alias2=Nombre2` (también acepta `ignorar` como valor).
   - Fusiona alias con el mismo nombre asignado (sin tildes/mayúsculas) mediante
     `IdentityResolver`; conserva el primer display canónico.
   - Reutiliza mappings de repositorios anteriores sin volver a preguntar.
   - Pregunta el nombre del grupo una sola vez tras el primer repositorio.
   - Filtra contribuidores ignorados antes de calcular porcentajes.
4. Análisis determinista final con `analyze_contributions(...)` sobre todos los
   eventos de todos los repositorios.
5. Narrativa cualitativa con `LocalNarrativeGenerator` (ISSUE-04) por cada
   contribuidor humano usando solo su nombre asignado y contexto sin porcentajes
   ni aliases crudos; `forbidden_tokens` incluye los aliases crudos de la persona.
6. PDF con `fpdf2` y fuente TTF Unicode (Arial/Segoe UI en Windows; DejaVu en
   Linux; fallback Helvetica):
   - Archivo: `analisis_contribucion_<slug_grupo>_YYYYMMDD_HHMMSS.pdf`.
   - Título: `Análisis contribución de trabajo (<nombre del grupo>)`.
   - Subtítulo: `(<nombres asignados humanos ordenados alfabéticamente>)`.
   - Primera sección obligatoria: `Metodología y Criterios de Evaluación`,
     explicando 70 % líneas + 30 % commits/PRs, las 5 categorías, exclusión de
     archivos fuera de categorías en Sección 2, bots en Sección 1 etiquetados
     `[IA/Bot]` y `--hide-bots`, y Sección 2 exclusiva de humanos.
   - Sección 1: Contribución Global (tabla).
   - Sección 2: Desglose por Categorías Técnicas (solo humanos, las 5 categorías).
   - Sección 3: Perfiles Individuales (narrativa por nombre asignado).
7. Sin cambios en `models.py` ni `config.py`.

---

## 2. Archivos (2 de producción + 2 de test + `pyproject.toml`)

```text
src/repo_contrib/
├── pdf_generator.py     # ReportContent, build_report_content, build_report_filename,
│                        # render_pdf, write_report_pdf, methodologies
└── cli.py               # app typer, analyze, prompts interactivos, orquestación
tests/
├── test_pdf_generator.py
└── test_cli.py
pyproject.toml           # [project.scripts] repo-contrib = "repo_contrib.cli:app"
```

---

## 3. Contratos de `pdf_generator.py`

```python
METHODOLOGY_TITLE = "Metodología y Criterios de Evaluación"
SECTION1_TITLE = "Sección 1: Contribución Global"
SECTION2_TITLE = "Sección 2: Desglose por Categorías Técnicas (solo humanos)"
SECTION3_TITLE = "Sección 3: Perfiles Individuales"
METHODOLOGY_PARAGRAPHS: tuple[str, ...]
CATEGORY_LABELS: dict[CategoryEnum, str]

class ReportContributorRow(BaseModel): ...
class ReportCategoryRow(BaseModel): ...
class ReportCategoryBlock(BaseModel): ...
class ReportNarrativeBlock(BaseModel): ...
class ReportContent(BaseModel): ...

def category_label(category: CategoryEnum) -> str: ...
def build_report_filename(group_name: str, now: datetime | None = None) -> str: ...
def build_report_content(
    group_name: str,
    analysis: AnalysisResult,
    narratives: Sequence[PersonNarrative],
    *,
    hide_bots: bool = False,
) -> ReportContent: ...
def render_pdf(report: ReportContent, output_path: Path | str) -> Path: ...
def write_report_pdf(
    report: ReportContent,
    output_dir: Path | str,
    *,
    now: datetime | None = None,
) -> Path: ...
```

Reglas:
- `build_report_content`: título/subtítulo exactos; `methodology_paragraphs`
  siempre presente; Sección 1 desde `analysis.section1.contributors` (excluye bots
  si `hide_bots=True`); Sección 2 con las 5 categorías en orden de `CategoryEnum`
  y solo filas humanas; Sección 3 narrativas ordenadas por `assigned_name`.
- `build_report_filename`: slug sin tildes, minúsculas, no alfanumérico → `-`,
  colapsado y recortado; fallback `grupo`; timestamp local `%Y%m%d_%H%M%S`.
- `render_pdf`: crea directorios padre, registra TTF Unicode con `add_font`,
  escribe título, subtítulo, metodología, secciones 1–3 y devuelve la ruta.

---

## 4. Contratos de `cli.py`

```python
app = typer.Typer(...)

@app.command()
def analyze(
    urls: list[str] = typer.Argument(...),
    model: str = typer.Option("qwen3.5:9b", "--model", "-m"),
    out: Path = typer.Option(Path("./informes"), "--out", "-o"),
    hide_bots: bool = typer.Option(False, "--hide-bots"),
    cache_dir: Path = typer.Option(Path("./cache"), "--cache-dir"),
    config: Path = typer.Option(DEFAULT_CONFIG_PATH, "--config"),
    ollama_url: str = typer.Option(DEFAULT_OLLAMA_BASE_URL, "--ollama-url"),
    ollama_timeout: float = typer.Option(120.0, "--ollama-timeout"),
) -> None: ...
```

Detalles de interacción:
- Tabla rich con columnas Tipo / Username / Email / Nombre.
- Prompt de nombre asignado: `Nombre real asignado para <alias> (o 'ignorar', o 'batch')`.
- Prompt batch: `Asignaciones en lote (alias=Nombre; ...)`.
- Prompt grupo: `Nombre del grupo`.
- Salida final: título del informe y `Informe PDF generado: <ruta>`.
- Errores de ingesta se reportan con `typer.Exit(code=1)`.

---

## 5. Tests TDD

### `tests/test_pdf_generator.py`
1. `test_build_report_content_title_subtitle_and_methodology`
2. `test_build_report_content_section1_includes_bots_labelled_by_default`
3. `test_build_report_content_section2_has_five_categories_and_only_humans`
4. `test_build_report_content_section3_lists_assigned_names_sorted`
5. `test_hide_bots_removes_bots_from_report`
6. `test_build_report_filename_slug_and_timestamp`
7. `test_build_report_filename_falls_back_to_grupo_for_empty_slug`
8. `test_render_pdf_writes_unicode_pdf`
9. `test_write_report_pdf_uses_group_slug_and_timestamp`

### `tests/test_cli.py`
10. `test_help_shows_analyze_command_and_options`
11. `test_e2e_analyze_mocks_github_ollama_and_git_generates_pdf`
12. `test_cli_reuses_mappings_across_repositories_without_reprompting`
13. `test_cli_fuses_aliases_and_ignores_contributor`
14. `test_cli_batch_mode_assigns_all_names_at_once`
15. `test_cli_hide_bots_excludes_bot_from_section1_and_prompts`

---

## 6. Criterios de aceptación

- [ ] `repo-contrib analyze ...` disponible vía `[project.scripts]`.
- [ ] Prompts interactivos con fusión de alias, `ignorar`, `batch` y nombre de grupo único.
- [ ] Reutilización de mappings entre repos y exclusión de ignorados.
- [ ] PDF UTF-8 con título/subtítulo exactos, metodología inicial y secciones 1–3.
- [ ] Nombre de archivo con slug y timestamp `YYYYMMDD_HHMMSS`.
- [ ] E2E con GitHub (`respx`), Ollama (`respx`) y `subprocess.run` falso genera PDF válido.
- [ ] `pytest` y `ruff check .` en verde; máximo 5 archivos de producción (se usan 2).

**Fin del plan ISSUE-05 — Estado: Approved**
