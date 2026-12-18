# ISSUE-03 Review: Clasificador + Motor Determinista — Approved

**Estado:** `Approved`
**Fecha:** 2026-12-18
**Plan:** `.sdd/specs/ISSUE-03-plan.md`

## Resumen

Se aprueba el plan de ISSUE-03 con 3 archivos de producción (`identity.py`,
`classifier.py`, `percentage_engine.py`) y 3 módulos de test (22 tests).

## Decisiones verificadas

| Requisito | Decisión |
|-----------|----------|
| 5 categorías exactas | `CategoryEnum` de ISSUE-01; clasificador devuelve `CategoryEnum | None`. |
| Archivos fuera de categorías | README, imágenes y configs genéricas → `None`: suman en Sección 1, no en Sección 2. |
| Fórmula Sección 1 | `0.70 * líneas + 0.30 * eventos`, redondeo a 2 decimales. |
| Componente 30 % | PRs si existen eventos `PULL_REQUEST`; si no, commits. `PUSH` no computa. |
| Bots | Visibles por defecto con sufijo `[IA/Bot]`; `hide_bots=True` los excluye y renormaliza humanos. |
| Sección 2 | Solo humanos (`is_ai_bot is False`), normalizada al 100 % por categoría, 2 decimales. |
| Identidades | `IdentityResolver` fusiona alias con el mismo nombre normalizado (sin tildes/mayúsculas). |
| Determinismo | Python puro, sin red ni LLM; orden estable por porcentaje y nombre. |

## Checklist

- [x] Sin cambios en `models.py`, `config.py` ni módulos de ISSUE-02.
- [x] Clasificación previa a extensión para patrones específicos.
- [x] Tests cubren pesos 70/30, PRs vs commits, bots, fusión, exclusión de `None`, redondeo y determinismo.
- [x] Gate `pytest` + `ruff check .`.

**Fin de la revisión ISSUE-03 — Estado: Approved**
