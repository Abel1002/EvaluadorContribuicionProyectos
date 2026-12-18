"""Tests del generador de contenido y PDF del informe (ISSUE-05)."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

import pytest
from repo_contrib.colors import BOT_GREYS, PALETTE, ContributorColorAssigner
from repo_contrib.donut import DonutSlice

from repo_contrib import pdf_generator
from repo_contrib.ingest_models import (
    AuthorIdentity,
    ChangeType,
    EventSource,
    FileChange,
    IngestedEvent,
)
from repo_contrib.models import CategoryEnum, IdentityMapping, PersonNarrative
from repo_contrib.pdf_generator import (
    METHODOLOGY_TITLE,
    SECTION1_TITLE,
    SECTION2_TITLE,
    SECTION3_TITLE,
    build_report_content,
    build_report_filename,
    category_label,
    render_pdf,
    write_report_pdf,
)
from repo_contrib.percentage_engine import analyze_contributions

ANA = AuthorIdentity(name="Ana Pérez", email="ana@example.com", username="ana-dev")
LUIS = AuthorIdentity(name="Luis Gómez", email="luis@example.com", username="luis-dev")
BOT = AuthorIdentity(
    name="dependabot[bot]",
    email="dependabot[bot]@users.noreply.github.com",
    username="dependabot[bot]",
)
MAPPINGS = [
    IdentityMapping(
        username="ana-dev",
        email="ana@example.com",
        assigned_name="Ana Pérez",
    ),
    IdentityMapping(
        username="luis-dev",
        email="luis@example.com",
        assigned_name="Luis Gómez",
    ),
]


def _file(path: str, added: int = 0, removed: int = 0) -> FileChange:
    return FileChange(
        path=path,
        change_type=ChangeType.MODIFY,
        added_lines=added,
        removed_lines=removed,
    )


def _commit(
    sha: str,
    author: AuthorIdentity,
    files: list[FileChange],
    *,
    is_bot: bool = False,
) -> IngestedEvent:
    return IngestedEvent(
        source=EventSource.COMMIT,
        identifier=sha,
        author=author,
        timestamp="2026-01-01T00:00:00+00:00",
        message=f"feat: {sha}",
        files=files,
        is_ai_bot=is_bot,
        counts_towards_totals=True,
    )


def _events() -> list[IngestedEvent]:
    return [
        _commit(
            "a1",
            ANA,
            [_file("src/App.tsx", added=100), _file("README.md", added=30)],
        ),
        _commit("a2", ANA, [_file("src/app.py", added=50, removed=10)]),
        _commit("b1", LUIS, [_file("src/app.py", added=40)]),
        _commit("bot1", BOT, [_file("src/bot.py", added=200)], is_bot=True),
    ]


def _narratives() -> list[PersonNarrative]:
    return [
        PersonNarrative(
            assigned_name="Luis Gómez",
            contributions_summary="Luis Gómez ha trabajado en backend.",
        ),
        PersonNarrative(
            assigned_name="Ana Pérez",
            contributions_summary="Ana Pérez ha trabajado en frontend y backend.",
        ),
    ]


def _analysis(hide_bots: bool = False):
    return analyze_contributions(
        _events(),
        identity_mappings=MAPPINGS,
        hide_bots=hide_bots,
    )


def test_build_report_content_title_subtitle_and_methodology():
    content = build_report_content("Equipo Alpha", _analysis(), _narratives())

    assert content.group_name == "Equipo Alpha"
    assert content.title == "Análisis contribución de trabajo (Equipo Alpha)"
    assert content.subtitle == "(Ana Pérez, Luis Gómez)"
    assert content.methodology_title == METHODOLOGY_TITLE
    assert METHODOLOGY_TITLE == "Metodología y Criterios de Evaluación"
    assert content.section1_title == SECTION1_TITLE
    assert content.section2_title == SECTION2_TITLE
    assert content.section3_title == SECTION3_TITLE

    methodology = " ".join(content.methodology_paragraphs)
    assert len(content.methodology_paragraphs) >= 4
    assert "70" in methodology and "30" in methodology
    assert "5 categorías" in methodology
    for category in CategoryEnum:
        assert category.value in methodology
    assert "[IA/Bot]" in methodology
    assert "--hide-bots" in methodology
    assert "human" in methodology.lower()
    assert "2 decimales" in methodology


def test_build_report_content_section1_includes_bots_labelled_by_default():
    content = build_report_content("Equipo Alpha", _analysis(), _narratives())
    rows = {row.display_name: row for row in content.section1_rows}

    assert "Ana Pérez" in rows
    assert "Luis Gómez" in rows
    assert rows["Ana Pérez"].is_bot is False
    assert rows["Luis Gómez"].is_bot is False
    bot_names = [name for name in rows if "IA/Bot" in name]
    assert bot_names == ["dependabot[bot] [IA/Bot]"]
    assert rows[bot_names[0]].is_bot is True
    assert content.section1_event_basis == "commit"
    assert content.section1_total_lines == 430
    assert rows["Ana Pérez"].lines_added == 180
    assert rows["Ana Pérez"].lines_removed == 10
    assert rows["Luis Gómez"].commit_count == 1


def test_build_report_content_section2_has_five_categories_and_only_humans():
    content = build_report_content("Equipo Alpha", _analysis(), _narratives())

    assert [block.category for block in content.section2_blocks] == list(CategoryEnum)
    for block in content.section2_blocks:
        assert block.label == category_label(block.category)
        assert block.category.value in block.label
        for row in block.rows:
            assert row.assigned_name in {"Ana Pérez", "Luis Gómez"}
            assert "dependabot" not in row.assigned_name.lower()
            assert "[IA/Bot]" not in row.assigned_name

    blocks = {block.category: block for block in content.section2_blocks}
    backend = blocks[CategoryEnum.BACKEND]
    assert backend.total_lines == 100
    backend_rows = {row.assigned_name: row for row in backend.rows}
    assert backend_rows["Ana Pérez"].lines == 60
    assert backend_rows["Ana Pérez"].percentage == 60.0
    assert backend_rows["Luis Gómez"].lines == 40
    assert backend_rows["Luis Gómez"].percentage == 40.0

    frontend = blocks[CategoryEnum.FRONTEND]
    assert frontend.total_lines == 100
    assert frontend.rows[0].assigned_name == "Ana Pérez"
    assert frontend.rows[0].percentage == 100.0

    for category in (
        CategoryEnum.CONNECTIONS_API_SERVERS,
        CategoryEnum.DATA_CLEANUP,
        CategoryEnum.ML_IA_AUTOMATIZACIONES,
    ):
        assert blocks[category].total_lines == 0
        assert blocks[category].rows == []


def test_build_report_content_section3_lists_assigned_names_sorted():
    content = build_report_content("Equipo Alpha", _analysis(), _narratives())

    assert [item.assigned_name for item in content.section3_narratives] == [
        "Ana Pérez",
        "Luis Gómez",
    ]
    assert content.section3_narratives[0].summary == (
        "Ana Pérez ha trabajado en frontend y backend."
    )
    assert content.section3_narratives[1].summary == (
        "Luis Gómez ha trabajado en backend."
    )


def test_hide_bots_removes_bots_from_report():
    content = build_report_content(
        "Equipo Alpha",
        _analysis(hide_bots=True),
        _narratives(),
        hide_bots=True,
    )

    assert [row.display_name for row in content.section1_rows] == [
        "Ana Pérez",
        "Luis Gómez",
    ]
    assert all(row.is_bot is False for row in content.section1_rows)
    assert all("IA/Bot" not in row.display_name for row in content.section1_rows)
    assert content.subtitle == "(Ana Pérez, Luis Gómez)"
    assert content.section1_total_lines == 230
    assert all(
        "dependabot" not in row.assigned_name.lower()
        for block in content.section2_blocks
        for row in block.rows
    )


def test_build_report_filename_slug_and_timestamp():
    fixed = datetime(2026, 12, 18, 10, 15, 30)

    filename = build_report_filename("Equipo Ágil / Alpha", now=fixed)

    assert filename == "analisis_contribucion_equipo-agil-alpha_20261218_101530.pdf"
    assert re.fullmatch(
        r"analisis_contribucion_[a-z0-9-]+_\d{8}_\d{6}\.pdf",
        filename,
    )


def test_build_report_filename_falls_back_to_grupo_for_empty_slug():
    fixed = datetime(2026, 12, 18, 10, 15, 30)

    assert (
        build_report_filename("¡¡!!!", now=fixed)
        == "analisis_contribucion_grupo_20261218_101530.pdf"
    )


def test_render_pdf_writes_unicode_pdf(tmp_path: Path):
    report = build_report_content("Equipo Ñandú", _analysis(), _narratives())
    output_path = tmp_path / "sub" / "informe.pdf"

    result = render_pdf(report, output_path)

    assert result == output_path
    data = output_path.read_bytes()
    assert data.startswith(b"%PDF-")
    assert len(data) > 1000
    assert data.rstrip().endswith(b"%%EOF")


def test_write_report_pdf_uses_group_slug_and_timestamp(tmp_path: Path):
    report = build_report_content("Equipo Alpha", _analysis(), _narratives())
    fixed = datetime(2026, 12, 18, 10, 15, 30)
    out_dir = tmp_path / "informes"

    path = write_report_pdf(report, out_dir, now=fixed)

    assert path == out_dir / "analisis_contribucion_equipo-alpha_20261218_101530.pdf"
    assert path.exists()
    assert path.read_bytes().startswith(b"%PDF-")


# --- ISSUE-07: colores por contribuidor, leyendas y donuts ----------------------


class _DonutSpy:
    """Registra cada bloque donut dibujado: (centro, slices) en orden de aparición."""

    def __init__(self, real) -> None:
        self.real = real
        self.calls: list[tuple[str, list[DonutSlice]]] = []

    def __call__(self, pdf, family, slices, *, center_label, **kwargs):
        self.calls.append((center_label, list(slices)))
        return self.real(pdf, family, slices, center_label=center_label, **kwargs)


@pytest.fixture
def donut_spy(monkeypatch: pytest.MonkeyPatch) -> _DonutSpy:
    spy = _DonutSpy(pdf_generator.draw_donut_block)
    monkeypatch.setattr(pdf_generator, "draw_donut_block", spy)
    return spy


def _ana_only_events():
    return [_commit("a1", ANA, [_file("src/App.tsx", added=100)])]


def test_report_content_maps_consistent_colors_across_sections():
    report = build_report_content("Equipo Alpha", _analysis(), _narratives())

    expected = ContributorColorAssigner(
        ["Ana Pérez", "Luis Gómez"],
        bot_names=["dependabot[bot] [IA/Bot]"],
    ).as_mapping()
    assert report.color_by_name == expected
    assert report.color_by_name["Ana Pérez"] in PALETTE
    assert report.color_by_name["Luis Gómez"] in PALETTE
    assert report.color_by_name["Ana Pérez"] != report.color_by_name["Luis Gómez"]


def test_bot_color_is_grey_in_section1_only(tmp_path: Path, donut_spy: _DonutSpy):
    report = build_report_content("Equipo Alpha", _analysis(), _narratives())

    bot_color = report.color_by_name["dependabot[bot] [IA/Bot]"]
    assert bot_color in BOT_GREYS
    assert bot_color not in PALETTE

    render_pdf(report, tmp_path / "bots.pdf")

    section1 = next(slices for label, slices in donut_spy.calls if label == "100 %")
    assert any(slice_.color in BOT_GREYS for slice_ in section1)
    for label, slices in donut_spy.calls:
        if label != "100 %":
            assert all(slice_.color not in BOT_GREYS for slice_ in slices)


def test_render_pdf_with_donuts_is_valid_and_non_empty(tmp_path: Path, donut_spy):
    report = build_report_content("Equipo Alpha", _analysis(), _narratives())
    output_path = tmp_path / "donuts.pdf"

    render_pdf(report, output_path)

    data = output_path.read_bytes()
    assert data.startswith(b"%PDF-")
    assert len(data) > 1000
    assert data.rstrip().endswith(b"%%EOF")
    assert donut_spy.calls, "Debe dibujarse al menos un donut"


def test_section2_donuts_only_for_active_categories_and_no_bots(
    tmp_path: Path, donut_spy
):
    report = build_report_content("Equipo Alpha", _analysis(), _narratives())

    render_pdf(report, tmp_path / "informe.pdf")

    labels = [label for label, _ in donut_spy.calls]
    # Sección 1 + categorías con actividad humana (frontend y backend).
    assert labels == ["100 %", "Frontend", "Backend"]

    section2_slices = [
        slice_
        for label, slices in donut_spy.calls
        if label != "100 %"
        for slice_ in slices
    ]
    assert section2_slices
    for slice_ in section2_slices:
        assert slice_.label in {"Ana Pérez", "Luis Gómez"}
        assert "bot" not in slice_.label.lower()
        assert slice_.color in PALETTE


def test_same_person_same_color_in_section1_and_section2(
    tmp_path: Path, donut_spy
):
    report = build_report_content("Equipo Alpha", _analysis(), _narratives())

    render_pdf(report, tmp_path / "informe.pdf")

    section1 = next(slices for label, slices in donut_spy.calls if label == "100 %")
    section1_colors = {slice_.label: slice_.color for slice_ in section1}
    for label, slices in donut_spy.calls:
        if label == "100 %":
            continue
        for slice_ in slices:
            assert slice_.color == section1_colors[slice_.label]
            assert slice_.color == report.color_by_name[slice_.label]


def test_donut_legend_has_no_usernames_or_emails(tmp_path: Path, donut_spy):
    report = build_report_content("Equipo Alpha", _analysis(), _narratives())

    render_pdf(report, tmp_path / "informe.pdf")

    for _, slices in donut_spy.calls:
        for slice_ in slices:
            assert "@" not in slice_.label
            assert "ana-dev" not in slice_.label
            assert "luis-dev" not in slice_.label
            assert "@" not in slice_.value_text


def test_single_contributor_full_ring_pdf_is_valid(tmp_path: Path, donut_spy):
    analysis = analyze_contributions(
        _ana_only_events(),
        identity_mappings=MAPPINGS,
    )
    report = build_report_content(
        "Solo Ana",
        analysis,
        [PersonNarrative(assigned_name="Ana Pérez", contributions_summary="Resumen.")],
    )
    output_path = tmp_path / "solo.pdf"

    render_pdf(report, output_path)

    assert output_path.read_bytes().startswith(b"%PDF-")
    section1 = next(slices for label, slices in donut_spy.calls if label == "100 %")
    assert len(section1) == 1
    assert section1[0].label == "Ana Pérez"
    assert section1[0].value == pytest.approx(100.0)


def test_many_contributors_render_without_error(tmp_path: Path, donut_spy):
    events = [
        _commit(f"c{index}", _author(index), [_file("src/app.py", added=10 + index)])
        for index in range(12)
    ]
    analysis = analyze_contributions(events)
    report = build_report_content("Grupo Grande", analysis, [])

    output_path = tmp_path / "grande.pdf"
    render_pdf(report, output_path)

    assert output_path.read_bytes().startswith(b"%PDF-")
    assert len({color for color in report.color_by_name.values()}) == 12


def _author(index: int) -> AuthorIdentity:
    return AuthorIdentity(
        name=f"Alumno {index:02d}",
        email=f"alumno{index}@example.com",
        username=f"alumno-{index}",
    )
