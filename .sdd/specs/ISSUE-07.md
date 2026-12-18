# ISSUE-07: Paleta de colores por contribuidor, leyenda y donuts vectoriales en el PDF

**Estado:** `Approved`
**Depende de:** ISSUE-03 (porcentajes), ISSUE-05 (generador PDF), ISSUE-06 (proveedores LLM)
**ADR:** `.sdd/adr/ADR-005-vector-donut-charts.md`

---

## 1. Resumen

El PDF muestra cada contribuidor con un color RGB propio que se mantiene idéntico en
toda la página: Sección 1, todas las categorías de la Sección 2 y el acento de su ficha
en la Sección 3. Antes de cada tabla de contribución se dibuja un gráfico donut
vectorial con su leyenda. Todo se dibuja con primitivas de `fpdf2` (sin `matplotlib`).

Los porcentajes, conteos y reglas de privacidad **no cambian**.

## 2. Alcance

Incluido:

- Asignador determinista de colores RGB por nombre asignado.
- Gris neutro para bots/IA (solo Sección 1), fuera de la paleta de humanos.
- Donut vectorial (sectores poligonales + círculo blanco interior) con etiqueta central.
- Leyenda con cuadradito de color, nombre asignado y porcentaje.
- Donut + leyenda antes de la tabla global (Sección 1) y antes de cada tabla de
  categoría con actividad humana (Sección 2).
- Acento de color en cada ficha de la Sección 3.

Fuera de alcance:

- Cambios en `percentage_engine.py`, en el CLI o en los proveedores LLM.
- Estabilidad de color **entre informes distintos**: el color depende del conjunto
  de nombres del informe (orden alfabético). Dentro de un PDF es siempre consistente.

## 3. Paleta y asignación de colores

### 3.1 Humanos

Paleta base de 10 colores distinguibles en pantalla e impresión (RGB):

| # | Nombre     | RGB             | Hex       |
|---|------------|-----------------|-----------|
| 1 | azul       | (37, 99, 235)   | `#2563EB` |
| 2 | esmeralda  | (5, 150, 105)   | `#059669` |
| 3 | ámbar      | (217, 119, 6)   | `#D97706` |
| 4 | coral      | (239, 107, 90)  | `#EF6B5A` |
| 5 | violeta    | (124, 58, 237)  | `#7C3AED` |
| 6 | turquesa   | (20, 184, 166)  | `#14B8A6` |
| 7 | rosa       | (219, 39, 119)  | `#DB2777` |
| 8 | índigo     | (55, 48, 163)   | `#3730A3` |
| 9 | oliva      | (101, 124, 38)  | `#657C26` |
| 10| terracota  | (176, 84, 52)   | `#B05434` |

Reglas:

- Los nombres asignados únicos se ordenan de forma estable
  (`casefold`, luego el nombre) y reciben colores en ese orden.
- Con más de 10 humanos, los colores adicionales se generan de forma determinista
  mediante un recorrido de tono con ángulo áureo (HSL). No hay errores ni repeticiones.
- Un mismo nombre recibe siempre el mismo color dentro del informe.

### 3.2 Bots / IA

- Gris neutro, no pertenece a la paleta de humanos.
- Tonos en orden: `#9CA3AF`, `#6B7280`, `#4B5563`, `#B8BEC8`, cíclicos si hay más bots.
- Solo aparecen en la Sección 1 (la Sección 2 nunca los incluye).

## 4. Gráfico donut (vectorial)

Función `draw_donut` en `src/repo_contrib/donut.py`:

- Los valores se normalizan por su suma (el anillo siempre cierra en 360°).
- Cada sector es un polígono de paso ≤ 3°, dibujado en modo relleno.
- Círculo blanco interior con radio interior = 0,55 × radio exterior.
- Etiqueta central:
  - Sección 1: `100 %`.
  - Sección 2: nombre corto de la categoría (`Frontend`, `Backend`, `API`, `Datos`, `ML/IA`).

Casos límite:

- **Un único contribuidor al 100 %:** anillo completo (círculo relleno + círculo blanco).
- **Porciones < 1 %:** se dibujan con su ángulo real (mínimo 1 paso); la leyenda muestra
  el porcentaje exacto.
- **Valores a 0 o categorías sin actividad:** no se dibuja nada (ni donut ni leyenda).
- **Saltos de página:** el bloque (donut + leyenda) se comprueba con
  `will_page_break`; si no cabe, empieza en la página siguiente. Nunca queda cortado.

## 5. Leyenda

- Cuadradito de 3,5 mm con el color del contribuyente + `Nombre asignado — 42.50 %`.
- Con 8 o menos entradas, la leyenda va a la derecha del donut.
- Con más de 8, va debajo del donut en 2 columnas.
- Si la leyenda no cabe en la página, sus filas continúan en la siguiente sin cortar
  ninguna fila a la mitad.

## 6. Ubicación en el PDF

| Lugar                                   | Donut                                  | Leyenda            |
|-----------------------------------------|----------------------------------------|--------------------|
| Sección 1, antes de la tabla global     | Un donut con humanos y bots (gris)     | Todos los contribuyentes de la Sección 1 |
| Sección 2, por cada categoría con > 0 % | Un donut solo con humanos              | Solo humanos       |
| Sección 3, cabecera de cada ficha       | Punto de color (acento, sin donut)     | —                |

## 7. Modelo de datos

`ReportContent` gana un campo con valor por defecto (sin romper ISSUE-05/06):

```python
color_by_name: dict[str, tuple[int, int, int]] = Field(default_factory=dict)
```

`build_report_content` lo rellena con `ContributorColorAssigner` usando los nombres de
humanos de las Secciones 1, 2 y 3, y los bots de la Sección 1.

## 8. Archivos de producción (3)

```text
src/repo_contrib/
├── colors.py          # NUEVO: PALETTE, BOT_GREYS, ContributorColorAssigner
├── donut.py           # NUEVO: slice_spans, draw_donut, draw_legend, draw_donut_block
└── pdf_generator.py   # color_by_name, donut+leyenda en S1/S2, acento en S3
```

Además: `tests/test_colors.py` (nuevo), `tests/test_donut.py` (nuevo),
`tests/test_pdf_generator.py` (ampliado) y `pyproject.toml` (excluir `cache/` de ruff).

## 9. Plan TDD

Orden obligatorio: tests en rojo → commit → implementación mínima en verde.

### `tests/test_colors.py`

1. `test_palette_has_at_least_ten_distinct_rgb_colors`
2. `test_same_name_gets_same_color_within_assigner`
3. `test_order_of_input_does_not_change_colors`
4. `test_bots_get_neutral_grey_not_in_human_palette`
5. `test_more_than_ten_humans_are_distinct_and_never_error`

### `tests/test_donut.py`

6. `test_slice_spans_cover_full_circle_for_one_contributor`
7. `test_slice_spans_are_proportional_to_values`
8. `test_slice_span_for_tiny_share_is_positive`
9. `test_zero_values_produce_no_slices`
10. `test_full_ring_draws_filled_circle_plus_white_hole`
11. `test_block_without_activity_draws_nothing`
12. `test_block_moves_to_new_page_instead_of_splitting`

### `tests/test_pdf_generator.py` (ampliado)

13. `test_report_content_maps_consistent_colors_across_sections`
14. `test_bot_color_is_grey_in_section1_only`
15. `test_render_pdf_with_donuts_is_valid_and_non_empty`
16. `test_section2_donuts_only_for_active_categories_and_no_bots`
17. `test_single_contributor_full_ring_pdf_is_valid`
18. `test_donut_legend_has_no_usernames_or_emails`

## 10. Criterios de aceptación

- [ ] Mismo alumno = mismo color RGB en Sección 1, Sección 2 y Sección 3.
- [ ] Bots en gris neutro (`#9CA3AF` / `#6B7280`), solo en Sección 1.
- [ ] Un donut + leyenda antes de la tabla global y uno por categoría con actividad humana.
- [ ] Ningún donut vacío; un único contribuyente al 100 % produce anillo completo.
- [ ] Ningún bloque donut/leyenda queda cortado entre páginas.
- [ ] Solo nombres asignados en PDF: cero usernames ni emails crudos.
- [ ] `pytest` y `ruff check .` en verde.

**Fin de la spec ISSUE-07 — Estado: Approved**
