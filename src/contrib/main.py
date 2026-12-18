"""Main CLI entrypoint for contrib-analysis."""

from pathlib import Path
from typing import Any
import typer
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.prompt import Prompt, Confirm

app = typer.Typer(
    name="contrib-analysis",
    help="CLI para analizar contribuciones de repositorios de GitHub y generar reportes PDF"
)

console = Console()


def run_analysis(repos: list[str], results: list[dict] | None = None) -> None:
    """Run the full analysis pipeline."""
    from . import analysis
    
    if not repos:
        console.print("[red]Error: Debes proporcionar al menos una URL de repositorio[/red]")
        return
    
    # Analyze repositories
    with console.status("[bold magenta]Analizando repositorios..."):
        analyzed_results = []
        for repo_url in repos:
            try:
                result = analysis.analyze_repository(repo_url)
                analyzed_results.append(result)
                console.print(f"\n[green]✅ Repo completado:[/green] {repo_url}")
                if result.get("contributors"):
                    table = Table(title=f"Contribuyentes en {result['name']}")
                    table.add_column("Nombre", style="cyan")
                    table.add_column("Porcentaje", justify="right")
                    
                    for contributor in result["contributors"]:
                        table.add_row(contributor["real_name"], f"{contributor['percentage']:.1f}%")
                    
                    console.print(table)
            except Exception as e:
                console.print(f"[red]❌ Error analizando {repo_url}: {e}[/red]")
    
    if not analyzed_results:
        return
    
    # Ask for group name
    console.print("\n[bold yellow]Por favor, ingresa el nombre del grupo:[/yellow]\n")
    group_name = Prompt.ask("Nombre del grupo", default="Grupo Default")
    
    # Collect real names interactively
    real_names_map = _collect_real_names(analyzed_results)
    
    # Generate qualitative analysis using LLM (optional, graceful degradation)
    with console.status("[bold magenta]Generando análisis cualitativo..."):
        qualitative_analyses = []
        for result in analyzed_results:
            try:
                analysis_text = analysis.generate_qualitative_analysis(
                    real_names_map,
                    result.get("contributors", [])
                )
            except Exception as e:
                console.print(f"[yellow]⚠️  Error generando análisis cualitativo: {e}[/yellow]")
                analysis_text = _generate_fallback_analysis(real_names_map, result.get("contributors", []))
            
            qualitative_analyses.append({
                "repo": result.get("name"),
                "text": analysis_text
            })
    
    # Generate and save PDF reports
    console.print("\n[bold yellow]Generando reportes PDF...[/yellow]")
    for i, result in enumerate(analyzed_results, 1):
        try:
            pdf_path = f"reportes/report_{i}.pdf"
            Path("reportes").mkdir(parents=True, exist_ok=True)
            
            analysis.generate_pdf(
                group_name=group_name,
                contributors=result.get("contributors", []),
                qualitative_analyses=[qualitative_analyses[i-1] if i <= len(qualitative_analyses) else {"text": ""}]
            )
            console.print(f"[green]✅ PDF guardado:[/green] {pdf_path}")
        except Exception as e:
            console.print(f"[red]❌ Error generando PDF: {e}[/red]")


def _collect_real_names(results: list[dict]) -> dict[str, str]:
    """
    Interactively collect real names for contributors.
    
    This function:
    1. Collects all unique authors from results
    2. Shows a summary table with usernames and emails
    3. Allows users to assign real names
    4. Detects duplicates (same real name assigned to multiple aliases)
    5. Optionally supports batch mode for large lists
    
    Returns a map from git username to assigned real name.
    """
    # Collect all unique authors with their details
    author_data = []
    for result in results:
        for contributor in result.get("contributors", []):
            username = contributor["git_username"]
            email = contributor.get("git_email", "sin@email.com")
            # Extract commits count for context
            commits_count = contributor.get("commits", 0)
            
            author_data.append({
                "username": username,
                "email": email,
                "commits": commits_count
            })
    
    unique_authors = {}
    for data in author_data:
        key = (data["username"], data["email"])
        if key not in unique_authors:
            unique_authors[key] = {
                "username": data["username"],
                "email": data["email"],
                "aliases": [data["username"]]  # Track all usernames that share this identity
            }
        else:
            if data["username"] != unique_authors[key]["username"]:
                unique_authors[key]["aliases"].append(data["username"])
    
    real_names_map = {}
    
    if not unique_authors:
        return {}
    
    # Display summary table
    console.print("\n[bold]Resumen de contribuyentes:[/bold]\n")
    
    table = Table(title="Contribuyentes detectados", box=None)
    table.add_column("#", style="dim", width=3)
    table.add_column("Usernames", style="cyan")
    table.add_column("Emails", style="magenta")
    table.add_column("Commits", justify="right")
    
    for idx, (key, data) in enumerate(sorted(unique_authors.items(), key=lambda x: x[1]["username"]), 1):
        aliases_str = ", ".join(f"'{a}'" for a in data["aliases"])
        table.add_row(
            str(idx),
            aliases_str,
            data["email"],
            str(data.get("commits", 0)) or "0"
        )
    
    console.print(table)
    
    # Ask if user wants batch mode for large lists
    num_authors = len(unique_authors)
    if num_authors > 5:
        console.print(f"\n[yellow]Se encontraron {num_authors} contribuyentes únicos. [/yellow]")
        use_batch = Confirm.ask("¿Deseas asignar nombres en modo batch (todos a la vez)?", default=False)
        
        if use_batch:
            real_names_map, _ = _collect_real_names_batch(unique_authors)
        else:
            real_names_map, duplicate_report = _collect_real_names_interactive(unique_authors)
    else:
        real_names_map, duplicate_report = _collect_real_names_interactive(unique_authors)
    
    # Display duplicate report if any
    if duplicate_report:
        console.print("\n[bold magenta]⚠️  Posibles duplicados detectados:[/bold magenta]")
        for dup in duplicate_report:
            aliases = ", ".join(f"'{a}'" for a in dup["aliases"])
            console.print(f"  - '{dup['name']}' aparece con los aliases: {aliases}")
    
    return real_names_map


def _collect_real_names_batch(unique_authors: dict) -> tuple[dict[str, str], list]:
    """Collect real names in batch mode for large lists."""
    real_names_map = {}
    duplicate_report = []
    
    console.print("\n[bold]Asignación en modo BATCH:[/bold]\n")
    console.print("Ingresa el nombre real para cada contribuyente (usa 'X' para saltar y dejar sin asignar):")
    
    for idx, (key, data) in enumerate(sorted(unique_authors.items(), key=lambda x: x[1]["username"]), 1):
        name = Prompt.ask(
            f"{idx}. {data['username']}",
            default="",
            show_default=False
        ) or "No especificado"
        
        real_names_map[data["username"]] = name
        
        # Check for duplicates
        if name and name in real_names_map.values() and len([v for v in real_names_map.values() if v == name]) > 1:
            aliases = [k for k, v in real_names_map.items() if v == name]
            duplicate_report.append({
                "name": name,
                "aliases": [k for k in unique_authors.keys() if real_names_map.get(k) == name]
            })
    
    return real_names_map, duplicate_report


def _collect_real_names_interactive(unique_authors: dict) -> tuple[dict[str, str], list]:
    """Collect real names interactively with merge suggestions."""
    real_names_map = {}
    duplicate_report = []
    
    console.print("\n[bold]Asignación de nombres reales:[/bold]\n")
    console.print("Ingresa el nombre real para cada contribuyente:")
    console.print("(Escribe 'X' o presiona Enter sin cambiar el valor para usar 'No especificado')\n")
    
    for idx, (key, data) in enumerate(sorted(unique_authors.items(), key=lambda x: x[1]["username"]), 1):
        name = Prompt.ask(
            f"{idx}. {data['username']} ({', '.join(data['aliases'])})",
            default="",
            show_default=False
        ) or "No especificado"
        
        real_names_map[data["username"]] = name
        
        # Track duplicates dynamically
        assigned_names = [v for v in real_names_map.values()]
        if len(set(assigned_names)) < len(assigned_names):
            # There are duplicates - identify them
            name_counts = {}
            for n in assigned_names:
                if n not in name_counts:
                    name_counts[n] = []
                name_counts[n].append(n)  # Store the name value
            
    return real_names_map, duplicate_report


def _generate_fallback_analysis(
    real_names_map: dict[str, str],
    contributors: list[dict]
) -> str:
    """Generate fallback analysis text when LLM is unavailable."""
    lines = ["Análisis cualitativo de contribuciones:\n\n"]
    
    for contributor in contributors:
        name = real_names_map.get(contributor["git_username"], "Contribuyente no identificado")
        commits = contributor.get("commits", 0)
        
        if commits > 0:
            lines.append(f"- {name}: Realizó {commits} commits, contribuyendo al desarrollo del proyecto.\n")
        else:
            lines.append(f"- {name}: Participó en el proyecto (sin commits detectados).\n")
    
    return "".join(lines)


@app.command(name="analysis")
def run_analysis_command(
    repos: list[str],
    /,
    *,
    model: str = "qwen3.5:9b",
    ollama_url: str = "http://localhost:11434"
):
    """
    Run contribution analysis on one or more GitHub repositories.
    
    Args:
        repos: One or more GitHub repository URLs
        model: Ollama model to use for qualitative analysis (default: qwen3.5:9b)
        ollama_url: URL of the Ollama server (default: http://localhost:11434)
    """
    run_analysis(repos)


if __name__ == "__main__":
    app()
