"""Generación del informe PDF UTF-8 con fpdf2 y contenido estructurado (ISSUE-05)."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

from fpdf import FPDF
from pydantic import BaseModel, ConfigDict, Field

from repo_contrib.colors import RGB, ContributorColorAssigner
from repo_contrib.donut import DonutSlice, donut_block_height, draw_donut_block
from repo_contrib.models import CategoryEnum, PersonNarrative
from repo_contrib.percentage_engine import AnalysisResult

METHODOLOGY_TITLE = "Metodología y Criterios de Evaluación"
SECTION1_TITLE = "Sección 1: Contribución Global"
SECTION2_TITLE = "Sección 2: Desglose por Categorías Técnicas (solo humanos)"
SECTION3_TITLE = "Sección 3: Perfiles Individuales"

CATEGORY_LABELS: dict[CategoryEnum, str] = {
    CategoryEnum.FRONTEND: "Frontend",
    CategoryEnum.BACKEND: "Backend",
    CategoryEnum.CONNECTIONS_API_SERVERS: "Conexiones API y servidores",
    CategoryEnum.DATA_CLEANUP: "Limpieza de datos",
    CategoryEnum.ML_IA_AUTOMATIZACIONES: "ML, IA y automatizaciones",
}

CATEGORY_SHORT_LABELS: dict[CategoryEnum, str] = {
    CategoryEnum.FRONTEND: "Frontend",
    CategoryEnum.BACKEND: "Backend",
    CategoryEnum.CONNECTIONS_API_SERVERS: "API",
    CategoryEnum.DATA_CLEANUP: "Datos",
    CategoryEnum.ML_IA_AUTOMATIZACIONES: "ML/IA",
}

GLOBAL_CENTER_LABEL = "100 %"
FALLBACK_COLOR: RGB = (107, 114, 128)

METHODOLOGY_PARAGRAPHS: tuple[str, ...] = (
    (
        "Todos los conteos y porcentajes se calculan de forma 100 % determinista en "
        "Python y se redondean a 2 decimales. El modelo local de IA solo redacta texto "
        "cualitativo y nunca calcula porcentajes."
    ),
    (
        "Sección 1 (Contribución Global): aplica una ponderación del 70 % a las líneas "
        "añadidas y eliminadas y del 30 % a la actividad. Si existen pull requests se "
        "usa su recuento; en caso contrario se usan los commits. Los eventos push no "
        "puntúan."
    ),
    (
        "Sección 2 (Categorías): distribuye únicamente contribuciones humanas entre "
        "las 5 categorías técnicas: frontend, backend, conexiones_api_servidores, "
        "limpieza_datos y ml_ia_automatizaciones. Los archivos fuera de estas "
        "categorías (README, imágenes, configuración genérica) no computan en la "
        "Sección 2."
    ),
    (
        "Los bots e IA detectados aparecen en la Sección 1 etiquetados como [IA/Bot] "
        "salvo que se active --hide-bots, que los excluye y renormaliza el porcentaje "
        "global sobre los contribuidores humanos visibles. En la Sección 2 los bots se "
        "excluyen siempre y solo se incluyen contribuyentes humanos."
    ),
    (
        "La Sección 3 contiene perfiles individuales redactados con IA local usando "
        "únicamente el nombre asignado de cada persona, sin exponer usernames ni "
        "emails crudos. Los alias con el mismo nombre asignado se fusionan en una "
        "única entrada."
    ),
)

_FONT_CANDIDATES: tuple[tuple[Path, Path], ...] = (
    (Path("C:/Windows/Fonts/arial.ttf"), Path("C:/Windows/Fonts/arialbd.ttf")),
    (Path("C:/Windows/Fonts/segoeui.ttf"), Path("C:/Windows/Fonts/segoeuib.ttf")),
    (Path("C:/Windows/Fonts/calibri.ttf"), Path("C:/Windows/Fonts/calibrib.ttf")),
    (
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ),
    (Path("/Library/Fonts/Arial.ttf"), Path("/Library/Fonts/Arial Bold.ttf")),
    (
        Path("/System/Library/Fonts/Supplemental/Arial.ttf"),
        Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
    ),
)


class ReportContributorRow(BaseModel):
    """Fila de la Sección 1 (contribución global)."""

    model_config = ConfigDict(extra="forbid")

    display_name: str
    is_bot: bool = False
    percentage: float
    lines_added: int = 0
    lines_removed: int = 0
    commit_count: int = 0
    pr_count: int = 0


class ReportCategoryRow(BaseModel):
    """Fila humana dentro de una categoría técnica."""

    model_config = ConfigDict(extra="forbid")

    assigned_name: str
    lines: int = 0
    percentage: float = 0.0


class ReportCategoryBlock(BaseModel):
    """Bloque de una de las 5 categorías en la Sección 2."""

    model_config = ConfigDict(extra="forbid")

    category: CategoryEnum
    label: str
    total_lines: int = 0
    rows: list[ReportCategoryRow] = Field(default_factory=list)


class ReportNarrativeBlock(BaseModel):
    """Perfil individual narrativo de la Sección 3."""

    model_config = ConfigDict(extra="forbid")

    assigned_name: str
    summary: str


class ReportContent(BaseModel):
    """Contenido completo del informe listo para renderizar a PDF."""

    model_config = ConfigDict(extra="forbid")

    group_name: str
    title: str
    subtitle: str
    methodology_title: str = METHODOLOGY_TITLE
    methodology_paragraphs: list[str] = Field(default_factory=list)
    section1_title: str = SECTION1_TITLE
    section1_event_basis: str = "commit"
    section1_total_lines: int = 0
    section1_rows: list[ReportContributorRow] = Field(default_factory=list)
    section2_title: str = SECTION2_TITLE
    section2_blocks: list[ReportCategoryBlock] = Field(default_factory=list)
    section3_title: str = SECTION3_TITLE
    section3_narratives: list[ReportNarrativeBlock] = Field(default_factory=list)
    color_by_name: dict[str, tuple[int, int, int]] = Field(default_factory=dict)


def _color_of(report: ReportContent, name: str) -> RGB:
    return report.color_by_name.get(name, FALLBACK_COLOR)


def category_label(category: CategoryEnum) -> str:
    """Etiqueta legible que incluye el identificador exacto de la categoría."""
    return f"{CATEGORY_LABELS[category]} ({category.value})"


def _slugify(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    without_marks = "".join(
        character
        for character in decomposed
        if not unicodedata.combining(character)
    )
    slug = re.sub(r"[^a-z0-9]+", "-", without_marks.lower()).strip("-")
    return slug or "grupo"


def build_report_filename(
    group_name: str,
    now: datetime | None = None,
) -> str:
    """Construye ``analisis_contribucion_<slug>_YYYYMMDD_HHMMSS.pdf``."""
    timestamp = (now or datetime.now()).strftime("%Y%m%d_%H%M%S")
    return f"analisis_contribucion_{_slugify(group_name)}_{timestamp}.pdf"


def build_report_content(
    group_name: str,
    analysis: AnalysisResult,
    narratives: Sequence[PersonNarrative],
    *,
    hide_bots: bool = False,
) -> ReportContent:
    """Construye el contenido estructurado del informe a partir del análisis."""
    clean_group = group_name.strip()
    title = f"Análisis contribución de trabajo ({clean_group})"

    section1_rows: list[ReportContributorRow] = []
    for row in analysis.section1.contributors:
        if hide_bots and row.is_bot:
            continue
        section1_rows.append(
            ReportContributorRow(
                display_name=row.display_name,
                is_bot=row.is_bot,
                percentage=row.percentage,
                lines_added=row.lines_added,
                lines_removed=row.lines_removed,
                commit_count=row.commit_count,
                pr_count=row.pr_count,
            )
        )

    human_names = sorted(
        {row.display_name for row in section1_rows if not row.is_bot}
    )
    subtitle = f"({', '.join(human_names)})"

    blocks: list[ReportCategoryBlock] = []
    for category in CategoryEnum:
        shares = analysis.section2.categories.get(category, [])
        blocks.append(
            ReportCategoryBlock(
                category=category,
                label=category_label(category),
                total_lines=analysis.section2.totals_by_category.get(category, 0),
                rows=[
                    ReportCategoryRow(
                        assigned_name=share.assigned_name,
                        lines=share.lines,
                        percentage=share.percentage,
                    )
                    for share in shares
                ],
            )
        )

    ordered_narratives = sorted(
        narratives,
        key=lambda narrative: narrative.assigned_name,
    )
    narrative_blocks = [
        ReportNarrativeBlock(
            assigned_name=narrative.assigned_name,
            summary=narrative.contributions_summary,
        )
        for narrative in ordered_narratives
    ]

    human_roster = [row.display_name for row in section1_rows if not row.is_bot]
    human_roster += [
        share.assigned_name
        for shares in analysis.section2.categories.values()
        for share in shares
    ]
    human_roster += [narrative.assigned_name for narrative in narratives]
    bot_roster = [row.display_name for row in section1_rows if row.is_bot]
    color_by_name = ContributorColorAssigner(human_roster, bot_roster).as_mapping()

    return ReportContent(
        group_name=clean_group,
        title=title,
        subtitle=subtitle,
        methodology_title=METHODOLOGY_TITLE,
        methodology_paragraphs=list(METHODOLOGY_PARAGRAPHS),
        section1_title=SECTION1_TITLE,
        section1_event_basis=analysis.section1.event_basis,
        section1_total_lines=analysis.section1.total_lines,
        section1_rows=section1_rows,
        section2_title=SECTION2_TITLE,
        section2_blocks=blocks,
        section3_title=SECTION3_TITLE,
        section3_narratives=narrative_blocks,
        color_by_name=color_by_name,
    )


def _configure_fonts(pdf: FPDF) -> str:
    for regular, bold in _FONT_CANDIDATES:
        if not regular.exists():
            continue
        family = "ReportUnicode"
        pdf.add_font(family, "", str(regular))
        bold_path = bold if bold.exists() else regular
        pdf.add_font(family, "B", str(bold_path))
        return family
    return "Helvetica"


class _PdfWriter:
    def __init__(self, pdf: FPDF, family: str) -> None:
        self.pdf = pdf
        self.family = family

    def font(self, size: float, bold: bool = False) -> None:
        style = "B" if bold else ""
        if self.family == "Helvetica":
            self.pdf.set_font("Helvetica", style, size)
        else:
            self.pdf.set_font(self.family, style, size)

    def paragraph(
        self,
        text: str,
        *,
        size: float = 10.0,
        bold: bool = False,
        line_height: float = 5.0,
        space_after: float = 1.5,
    ) -> None:
        self.font(size, bold)
        self.pdf.multi_cell(
            0,
            line_height,
            text,
            align="L",
            new_x="LMARGIN",
            new_y="NEXT",
        )
        if space_after:
            self.pdf.ln(space_after)

    def table_row(
        self,
        cells: Sequence[str],
        widths: Sequence[float],
        *,
        header: bool = False,
    ) -> None:
        self.font(8.5, header)
        if header:
            self.pdf.set_fill_color(230, 232, 236)
        for index, (text, width) in enumerate(zip(cells, widths, strict=True)):
            align = "L" if index == 0 else "C"
            self.pdf.cell(
                width,
                7,
                text,
                border=1,
                align=align,
                fill=header,
                new_x="RIGHT",
                new_y="TOP",
            )
        self.pdf.ln(7)


def render_pdf(report: ReportContent, output_path: Path | str) -> Path:
    """Renderiza el informe a PDF UTF-8 y devuelve la ruta escrita."""
    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)

    pdf = FPDF(format="A4")
    pdf.set_margins(15, 15, 15)
    pdf.set_auto_page_break(auto=True, margin=15)
    family = _configure_fonts(pdf)
    pdf.set_title(report.title)
    pdf.add_page()
    writer = _PdfWriter(pdf, family)

    writer.paragraph(
        report.title,
        size=17,
        bold=True,
        line_height=8,
        space_after=2,
    )
    writer.paragraph(
        report.subtitle,
        size=11,
        line_height=6,
        space_after=4,
    )

    writer.paragraph(
        report.methodology_title,
        size=13.5,
        bold=True,
        line_height=7,
        space_after=2,
    )
    for paragraph in report.methodology_paragraphs:
        writer.paragraph(paragraph, size=9.5, line_height=5, space_after=1.5)
    pdf.ln(2)

    if report.section1_rows:
        heading_height = 7 + 1.5 + 5 + 1.5
        if pdf.will_page_break(heading_height + donut_block_height(len(report.section1_rows))):
            pdf.add_page()
    writer.paragraph(
        report.section1_title,
        size=13.5,
        bold=True,
        line_height=7,
        space_after=1.5,
    )
    basis = (
        "pull requests"
        if report.section1_event_basis == "pull_request"
        else "commits"
    )
    writer.paragraph(
        (
            f"Base de actividad: {basis}. "
            f"Líneas totales: {report.section1_total_lines}."
        ),
        size=9.5,
        line_height=5,
        space_after=1.5,
    )
    if report.section1_rows:
        draw_donut_block(
            pdf,
            family,
            [
                DonutSlice(
                    label=row.display_name,
                    value=row.percentage,
                    color=_color_of(report, row.display_name),
                    value_text=f"{row.percentage:.2f} %",
                )
                for row in report.section1_rows
            ],
            center_label=GLOBAL_CENTER_LABEL,
        )
        pdf.ln(2)
        widths = (70.0, 25.0, 40.0, 20.0, 25.0)
        writer.table_row(
            ("Contribuidor", "% Global", "Líneas (+/-)", "Commits", "PRs"),
            widths,
            header=True,
        )
        for row in report.section1_rows:
            writer.table_row(
                (
                    row.display_name,
                    f"{row.percentage:.2f} %",
                    f"+{row.lines_added} / -{row.lines_removed}",
                    str(row.commit_count),
                    str(row.pr_count),
                ),
                widths,
            )
    else:
        writer.paragraph("Sin contribuciones registradas.", size=10)
    pdf.ln(3)

    writer.paragraph(
        report.section2_title,
        size=13.5,
        bold=True,
        line_height=7,
        space_after=1.5,
    )
    for block in report.section2_blocks:
        if block.rows:
            title_height = 5.5 + 1.0
            if pdf.will_page_break(title_height + donut_block_height(len(block.rows))):
                pdf.add_page()
        writer.paragraph(
            f"{block.label} — {block.total_lines} líneas humanas",
            size=10.5,
            bold=True,
            line_height=5.5,
            space_after=1,
        )
        if block.rows:
            draw_donut_block(
                pdf,
                family,
                [
                    DonutSlice(
                        label=row.assigned_name,
                        value=row.percentage,
                        color=_color_of(report, row.assigned_name),
                        value_text=f"{row.percentage:.2f} %",
                    )
                    for row in block.rows
                ],
                center_label=CATEGORY_SHORT_LABELS[block.category],
            )
            pdf.ln(2)
            widths2 = (90.0, 45.0, 45.0)
            writer.table_row(
                ("Contribuidor", "% Categoría", "Líneas"),
                widths2,
                header=True,
            )
            for row in block.rows:
                writer.table_row(
                    (
                        row.assigned_name,
                        f"{row.percentage:.2f} %",
                        str(row.lines),
                    ),
                    widths2,
                )
        else:
            writer.paragraph(
                "Sin contribuciones humanas en esta categoría.",
                size=9.5,
                line_height=5,
                space_after=0.5,
            )
        pdf.ln(1.5)
    pdf.ln(2)

    writer.paragraph(
        report.section3_title,
        size=13.5,
        bold=True,
        line_height=7,
        space_after=1.5,
    )
    if report.section3_narratives:
        for item in report.section3_narratives:
            if pdf.will_page_break(5.5):
                pdf.add_page()
            accent_y = pdf.get_y()
            color = _color_of(report, item.assigned_name)
            pdf.set_fill_color(*color)
            pdf.circle(pdf.l_margin + 1.8, accent_y + 2.75, 1.8, style="F")
            pdf.set_x(pdf.l_margin + 5.0)
            writer.paragraph(
                item.assigned_name,
                size=11,
                bold=True,
                line_height=5.5,
                space_after=0.5,
            )
            writer.paragraph(
                item.summary,
                size=9.5,
                line_height=5,
                space_after=2.5,
            )
    else:
        writer.paragraph("Sin perfiles individuales.", size=10)

    pdf.output(str(destination))
    return destination


def write_report_pdf(
    report: ReportContent,
    output_dir: Path | str,
    *,
    now: datetime | None = None,
) -> Path:
    """Escribe el informe en ``output_dir`` con el nombre y timestamp exigidos."""
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    filename = build_report_filename(report.group_name, now=now)
    return render_pdf(report, directory / filename)
