"""Gráficos donut vectoriales con fpdf2 y su leyenda (ISSUE-07).

Todo se dibuja con primitivas vectoriales (sectores poligonales y círculos), sin
matplotlib ni imágenes raster. Los valores son porcentajes ya calculados en Python;
aquí solo se normalizan para cerrar el anillo en 360°.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from fpdf import FPDF

from repo_contrib.colors import RGB

OUTER_RADIUS_MM = 22.0
INNER_RATIO = 0.55
ARC_STEP_DEGREES = 3.0
LEGEND_ROW_MM = 5.5
LEGEND_SQUARE_MM = 3.5
LEGEND_TEXT_OFFSET_MM = 5.0
LEGEND_GAP_MM = 8.0
BLOCK_GAP_MM = 3.0
LEGEND_RIGHT_MAX_ENTRIES = 8
LEGEND_BELOW_COLUMNS = 2
CENTER_FONT_SIZE = 9.5
LEGEND_FONT_SIZE = 9.0


@dataclass(frozen=True)
class DonutSlice:
    """Sector del donut: etiqueta visible, valor, color RGB y texto de valor."""

    label: str
    value: float
    color: RGB
    value_text: str = ""


def slice_spans(values: Sequence[float]) -> list[tuple[float, float]]:
    """Ángulos (inicio, fin) en grados de cada valor positivo, normalizados a 360°.

    Los valores ≤ 0 no producen sector. El último sector termina exactamente en 360°.
    """
    positive = [value for value in values if value > 0]
    total = sum(positive)
    if total <= 0:
        return []

    spans: list[tuple[float, float]] = []
    start = 0.0
    for value in positive:
        end = start + value / total * 360.0
        spans.append((start, end))
        start = end
    start_last, _ = spans[-1]
    spans[-1] = (start_last, 360.0)
    return spans


def _arc_points(
    center_x: float,
    center_y: float,
    radius: float,
    start_degrees: float,
    end_degrees: float,
) -> list[tuple[float, float]]:
    """Puntos del arco en sentido horario desde las 12 en punto."""
    sweep = end_degrees - start_degrees
    steps = max(1, math.ceil(sweep / ARC_STEP_DEGREES))
    points: list[tuple[float, float]] = []
    for step in range(steps + 1):
        angle = math.radians(start_degrees + sweep * step / steps)
        points.append(
            (
                center_x + radius * math.sin(angle),
                center_y - radius * math.cos(angle),
            )
        )
    return points


def draw_donut(
    pdf: FPDF,
    family: str,
    slices: Sequence[DonutSlice],
    *,
    center_label: str,
    center_x: float,
    center_y: float,
    outer_radius: float = OUTER_RADIUS_MM,
) -> None:
    """Dibuja el donut con sectores poligonales y un círculo blanco interior.

    Sin valores positivos no dibuja nada. Un único sector al 100 % dibuja un anillo
    completo (círculo relleno + agujero blanco).
    """
    visible = [entry for entry in slices if entry.value > 0]
    if not visible:
        return

    inner_radius = outer_radius * INNER_RATIO
    spans = slice_spans([entry.value for entry in visible])

    for entry, (start, end) in zip(visible, spans, strict=True):
        pdf.set_fill_color(*entry.color)
        if len(visible) == 1:
            pdf.circle(center_x, center_y, outer_radius, style="F")
        else:
            points = [(center_x, center_y)]
            points.extend(
                _arc_points(center_x, center_y, outer_radius, start, end)
            )
            pdf.polygon(points, style="F")

    pdf.set_fill_color(255, 255, 255)
    pdf.circle(center_x, center_y, inner_radius, style="F")

    pdf.set_font(family, "B", CENTER_FONT_SIZE)
    pdf.set_text_color(0, 0, 0)
    pdf.set_xy(center_x - inner_radius, center_y - LEGEND_ROW_MM / 2)
    pdf.cell(2 * inner_radius, LEGEND_ROW_MM, center_label, align="C")


def _legend_text(entry: DonutSlice) -> str:
    if entry.value_text:
        return f"{entry.label} — {entry.value_text}"
    return entry.label


def draw_legend(
    pdf: FPDF,
    family: str,
    slices: Sequence[DonutSlice],
    *,
    x: float,
    y: float,
    width: float,
    columns: int = 1,
) -> float:
    """Dibuja la leyenda por filas sin cortar ninguna fila entre páginas.

    Devuelve la coordenada Y inmediatamente debajo de la última fila.
    """
    visible = [entry for entry in slices if entry.value > 0]
    column_width = width / columns
    cursor = y
    pdf.set_font(family, "", LEGEND_FONT_SIZE)
    pdf.set_text_color(0, 0, 0)

    for row_start in range(0, len(visible), columns):
        pdf.set_y(cursor)
        if pdf.will_page_break(LEGEND_ROW_MM):
            pdf.add_page()
            cursor = pdf.get_y()
        for column, entry in enumerate(visible[row_start : row_start + columns]):
            cell_x = x + column * column_width
            pdf.set_fill_color(*entry.color)
            pdf.rect(cell_x, cursor + 1.0, LEGEND_SQUARE_MM, LEGEND_SQUARE_MM, style="F")
            pdf.set_xy(cell_x + LEGEND_TEXT_OFFSET_MM, cursor)
            pdf.cell(column_width - LEGEND_TEXT_OFFSET_MM, LEGEND_ROW_MM, _legend_text(entry))
        cursor += LEGEND_ROW_MM
    return cursor


def donut_block_height(entry_count: int) -> float:
    """Altura total (mm) de un bloque donut + leyenda con ``entry_count`` entradas."""
    if entry_count <= 0:
        return 0.0
    diameter = 2 * OUTER_RADIUS_MM
    if entry_count <= LEGEND_RIGHT_MAX_ENTRIES:
        return max(diameter, entry_count * LEGEND_ROW_MM) + BLOCK_GAP_MM
    legend_rows = math.ceil(entry_count / LEGEND_BELOW_COLUMNS)
    return diameter + BLOCK_GAP_MM + legend_rows * LEGEND_ROW_MM + BLOCK_GAP_MM


def draw_donut_block(
    pdf: FPDF,
    family: str,
    slices: Sequence[DonutSlice],
    *,
    center_label: str,
) -> bool:
    """Dibuja donut + leyenda como bloque indivisible; devuelve si dibujó algo.

    Con 8 o menos entradas la leyenda va a la derecha; con más, debajo en 2 columnas.
    Si el bloque no cabe en la página actual, empieza en la siguiente.
    """
    visible = [entry for entry in slices if entry.value > 0]
    if not visible:
        return False

    left = pdf.l_margin
    usable_width = pdf.w - pdf.l_margin - pdf.r_margin
    diameter = 2 * OUTER_RADIUS_MM
    legend_right = len(visible) <= LEGEND_RIGHT_MAX_ENTRIES
    block_height = donut_block_height(len(visible))

    if pdf.will_page_break(block_height):
        pdf.add_page()
    top = pdf.get_y()
    center_x = left + OUTER_RADIUS_MM
    center_y = top + OUTER_RADIUS_MM

    draw_donut(
        pdf,
        family,
        visible,
        center_label=center_label,
        center_x=center_x,
        center_y=center_y,
    )

    if legend_right:
        legend_x = left + diameter + LEGEND_GAP_MM
        legend_top = top + max(0.0, (diameter - len(visible) * LEGEND_ROW_MM) / 2)
        legend_end = draw_legend(
            pdf,
            family,
            visible,
            x=legend_x,
            y=legend_top,
            width=usable_width - (diameter + LEGEND_GAP_MM),
        )
        bottom = max(top + diameter, legend_end)
    else:
        bottom = draw_legend(
            pdf,
            family,
            visible,
            x=left,
            y=top + diameter + BLOCK_GAP_MM,
            width=usable_width,
            columns=LEGEND_BELOW_COLUMNS,
        )

    pdf.set_xy(left, bottom + BLOCK_GAP_MM)
    return True
