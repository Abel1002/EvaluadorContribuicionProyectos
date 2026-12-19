"""Tests del donut vectorial con fpdf2 y sus casos lÃ­mite (ISSUE-07)."""

from __future__ import annotations

import pytest
from fpdf import FPDF

from repo_contrib.colors import PALETTE
from repo_contrib.donut import DonutSlice, draw_donut, draw_donut_block, slice_spans
from repo_contrib.pdf_generator import _configure_fonts


class SpyPdf(FPDF):
    """FPDF que registra las primitivas de dibujo usadas por el donut."""

    def __init__(self) -> None:
        super().__init__(format="A4")
        self.set_margins(15, 15, 15)
        self.set_auto_page_break(auto=True, margin=15)
        self.family = _configure_fonts(self)
        self.polygon_calls = 0
        self.circle_calls: list[float] = []
        self.add_page()

    def polygon(self, *args, **kwargs):  # type: ignore[override]
        self.polygon_calls += 1
        return super().polygon(*args, **kwargs)

    def circle(self, x, y, radius, style=None):  # type: ignore[override]
        self.circle_calls.append(radius)
        return super().circle(x, y, radius, style=style)


def _slice(label: str, value: float, color=PALETTE[0]) -> DonutSlice:
    return DonutSlice(label=label, value=value, color=color, value_text=f"{value:.2f} %")


def test_slice_spans_cover_full_circle_for_one_contributor():
    assert slice_spans([100.0]) == [(0.0, 360.0)]


def test_slice_spans_are_proportional_to_values():
    spans = slice_spans([50.0, 25.0, 25.0])

    assert spans[0] == pytest.approx((0.0, 180.0))
    assert spans[1] == pytest.approx((180.0, 270.0))
    assert spans[2] == pytest.approx((270.0, 360.0))


def test_slice_span_for_tiny_share_is_positive():
    spans = slice_spans([99.5, 0.5])

    start, end = spans[1]
    assert end - start == pytest.approx(1.8)
    assert end - start > 0


def test_zero_values_produce_no_slices():
    assert slice_spans([]) == []
    assert slice_spans([0.0, 0.0]) == []
    assert slice_spans([0.0, 100.0]) == [(0.0, 360.0)]


def test_full_ring_draws_filled_circle_plus_white_hole():
    pdf = SpyPdf()

    draw_donut(
        pdf,
        pdf.family,
        [_slice("Ana PÃ©rez", 100.0)],
        center_label="100 %",
        center_x=60.0,
        center_y=80.0,
        outer_radius=22.0,
    )

    assert pdf.polygon_calls == 0
    assert len(pdf.circle_calls) == 2
    assert pdf.circle_calls[0] == pytest.approx(22.0)
    assert pdf.circle_calls[1] < 22.0


def test_multiple_slices_draw_polygons_and_white_hole():
    pdf = SpyPdf()

    draw_donut(
        pdf,
        pdf.family,
        [_slice("Ana PÃ©rez", 60.0), _slice("Luis GÃ³mez", 40.0, PALETTE[1])],
        center_label="100 %",
        center_x=60.0,
        center_y=80.0,
        outer_radius=22.0,
    )

    assert pdf.polygon_calls == 2
    assert len(pdf.circle_calls) == 1


def test_tiny_share_is_still_drawn_as_polygon():
    pdf = SpyPdf()

    draw_donut(
        pdf,
        pdf.family,
        [_slice("Ana PÃ©rez", 99.5), _slice("Luis GÃ³mez", 0.5, PALETTE[1])],
        center_label="100 %",
        center_x=60.0,
        center_y=80.0,
        outer_radius=22.0,
    )

    assert pdf.polygon_calls == 2


def test_block_without_activity_draws_nothing():
    pdf = SpyPdf()
    y_before = pdf.get_y()

    drawn = draw_donut_block(
        pdf,
        pdf.family,
        [_slice("Ana PÃ©rez", 0.0), _slice("Luis GÃ³mez", 0.0, PALETTE[1])],
        center_label="Frontend",
    )

    assert drawn is False
    assert pdf.polygon_calls == 0
    assert pdf.circle_calls == []
    assert pdf.get_y() == y_before


def test_block_moves_to_new_page_instead_of_splitting():
    pdf = SpyPdf()
    pdf.set_y(pdf.h - 25.0)

    drawn = draw_donut_block(
        pdf,
        pdf.family,
        [_slice("Ana PÃ©rez", 60.0), _slice("Luis GÃ³mez", 40.0, PALETTE[1])],
        center_label="Backend",
    )

    assert drawn is True
    assert pdf.page == 2
    assert pdf.get_y() < pdf.h / 2

