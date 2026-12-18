# ISSUE-05 Review: CLI Interactiva + PDF UTF-8 + E2E — Approved

**Estado:** `Approved`
**Fecha:** 2026-12-18
**Plan:** `.sdd/specs/ISSUE-05-plan.md`

## Resumen

Se aprueba el plan de ISSUE-05 con 2 archivos de producción
(`src/repo_contrib/pdf_generator.py`, `src/repo_contrib/cli.py`), el entry point
`repo-contrib` en `pyproject.toml` y 15 tests en `tests/test_pdf_generator.py` +
`tests/test_cli.py`.

## Decisiones verificadas

| Requisito | Decisión |
|-----------|----------|
| Entry point | `[project.scripts] repo-contrib = "repo_contrib.cli:app"`; comando `analyze` con `--model`, `--out`, `--hide-bots`. |
| CLI interactiva | Typer + Rich; tabla de contribuidores, prompts de nombres, `ignorar`, `batch`, grupo único. |
| Fusión de alias | `IdentityResolver` reutilizado; mismo nombre normalizado conserva display canónico. |
| Multi-repo | Mappings reutilizados entre URLs; eventos agregados y calculados determinísticamente. |
| Narrativa | `LocalNarrativeGenerator` por humano con solo nombre asignado y aliases crudos como `forbidden_tokens`. |
| PDF | fpdf2 con TTF Unicode (Arial/Segoe/DejaVu), título/subtítulo exactos, metodología inicial y secciones 1–3. |
| Archivo | `analisis_contribucion_<slug_grupo>_YYYYMMDD_HHMMSS.pdf`. |
| E2E | `CliRunner` + `respx` (GitHub y Ollama) + `subprocess.run` falso; PDF real verificado. |
| Congelados | Sin cambios en `models.py` ni `config.py`. |

## Checklist

- [x] La metodología explica 70/30, 5 categorías, exclusión de archivos fuera de
      categorías en Sección 2, bots en Sección 1 con `[IA/Bot]`/`--hide-bots` y
      Sección 2 solo humanos.
- [x] Sección 2 siempre contiene las 5 categorías y nunca bots.
- [x] Tests de PDF válido (cabecera `%PDF`, EOF, tamaño) y unicidad de nombres.
- [x] Gate `pytest` + `ruff check .`.

**Fin de la revisión ISSUE-05 — Estado: Approved**
