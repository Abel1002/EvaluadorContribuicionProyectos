"""PDF generation using fpdf2 with UTF-8 support."""

from fpdf import FPDF
from datetime import datetime


class MultiLangFPDF(FPDF):
    """Extended FPDF for UTF-8 support."""
    
    def header(self):
        # Overridden by subclasses if needed


def generate_pdf(
    group_name: str,
    contributors: list[dict],
    qualitative_analyses: list[dict]
) -> str:
    """
    Generate a PDF report for contribution analysis.
    
    Args:
        group_name: Name of the group (sección 2a)
        contributors: List of contributor dicts with real_name and percentage
        qualitative_analyses: List of dicts with repo name and qualitative text
        
    Returns:
        Path to generated PDF file
    """
    pdf = MultiLangFPDF(
        format="A4",
        unit="mm",
        margin=10,
        font_name="Helvetica",
        font_size=12,
        encoding="utf-8"
    )
    
    # Title section (sección 1)
    pdf.set_font("Arial", "B", 24)
    pdf.cell(0, 10, text=f"Análisis contribución de trabajo ({group_name})", ln=1, align='C')
    
    subtitle_parts = [c["real_name"] for c in contributors if c.get("real_name")]
    pdf.set_font("Arial", "I", 16)
    pdf.cell(0, 10, text=f"({', '.join(subtitle_parts) or 'Sin contribuyentes'}).", ln=1, align='C')
    
    # Date section
    pdf.set_font("Arial", "", 10)
    pdf.cell(0, 10, text=datetime.now().strftime("%d %b %Y"), ln=1)
    
    # Separator
    pdf.line(10, 25, 200, 25)
    
    # Contributors table (sección 1)
    pdf.set_font("Arial", "B", 14)
    pdf.cell(0, 10, text="Contribuyentes y porcentaje de trabajo:", ln=1, align='L')
    
    pdf.set_font("Arial", "", 12)
    # Table header
    pdf.cell(w=50, h=8, text="Nombre", border=1)
    pdf.cell(w=40, h=8, text="Porcentaje", border=1)
    pdf.line(10, 33, 90, 33)
    
    # Contributor rows
    for contributor in contributors:
        name = contributor.get("real_name") or contributor.get("git_username", "Sin nombre")
        percentage = f"{contributor.get('percentage', 0):.1f}%"
        pdf.cell(w=50, h=8, text=name, border=1)
        pdf.cell(w=40, h=8, text=percentage, border=1)
    
    pdf.line(10, 45 + len(contributors) * 9, 90, 45 + len(contributors) * 9)
    
    # Category analysis (sección 2)
    pdf.set_font("Arial", "B", 14)
    pdf.cell(0, 10, text="Categorías técnicas por contribuidor:", ln=1, align='L')
    
    # Simple grouping by contributor
    grouped = {}
    for idx, analysis in enumerate(qualitative_analyses):
        repo_name = analysis.get("repo") or "Repositorio"
        text = analysis.get("text", "")
        
        if repo_name not in grouped:
            grouped[repo_name] = {"entries": [], "categories": []}
        
        grouped[repo_name]["entries"].append({
            "name": contributors[idx].get("real_name") or contributors[idx].get("git_username"),
            "percentage": f"{contributors[idx].get('percentage', 0):.1f}%" if idx < len(contributors) else "N/A",
            "text": text
        })
    
    for repo_name, data in grouped.items():
        pdf.set_font("Arial", "B", 12)
        pdf.cell(0, 8, text=f"\n{repo_name}:", ln=1)
        
        pdf.set_font("Arial", "", 11)
        for entry in data["entries"]:
            name = entry["name"] or ""
            pct = entry["percentage"] or ""
            # Simplified: show as bullet point since we can't draw boxes easily
            pdf.cell(w=50, h=6, text=f"• {name} ({pct})", border=1)
    
    pdf.line(10, 200, 90, 200)  # Bottom border
    
    # Qualitative analysis section
    pdf.set_font("Arial", "B", 14)
    pdf.cell(0, 10, text="Análisis cualitativo:", ln=1, align='L')
    
    for analysis in qualitative_analyses:
        if analysis.get("text"):
            pdf.set_font("Arial", "", 11)
            pdf.multi_cell(0, 6, text=analysis["text"], fill=False)
            pdf.add_page()
    
    # Footer
    pdf.set_font("Arial", "I", 8)
    pdf.cell(0, 6, text=f"Generado por contrib-analysis | {datetime.now().strftime('%Y-%m-%d')}", ln=1)
    
    pdf.output(input_file=None)


def generate_pdf_v2(
    group_name: str,
    contributors: list[dict],
    qualitative_analyses: list[dict]
) -> str:
    """Generate a simple PDF without complex styling."""
    
    pdf = FPDF(encoding='utf-8')
    
    # Add page with title
    pdf.add_page()
    pdf.set_font("Helvetica", "", 20)
    pdf.cell(0, 10, f"Análisis contribución de trabajo ({group_name})", newlin=False)
    
    pdf.set_font_size(14)
    pdf.cell(newline=True)
    
    # Contributors section
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 8, "Contribuyentes:", newlin=1)
    pdf.cell(newline=True)
    
    pdf.set_font("Helvetica", "", 12)
    for c in contributors:
        name = c.get("real_name") or c.get("git_username", "")
        pct = f"{c.get('percentage', 0):.1f}%"
        pdf.cell(f"{len(name)*5}", 6, name)
        pdf.cell(20, 6, pct, border=1)
    
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(newline=True)
    pdf.cell(0, 8, "Análisis por repositorio:", newlin=1)
    
    # Add qualitative analysis per repo
    for i, analysis in enumerate(qualitative_analyses):
        if analysis.get("repo"):
            pdf.set_font("Helvetica", "B", 12)
            pdf.cell(0, 6, f"\n{analysis['repo']}:")
            pdf.cell(newline=True)
            
            pdf.set_font("Courier", "", 10)
            for line in analysis.get("text", "").split('\n'):
                if line:
                    pdf.multi_cell(0, 5, line)
    
    # Save PDF
    output_path = "reportes/contribucion_report.pdf"
    pdf.output(output_path)
    
    return output_path
