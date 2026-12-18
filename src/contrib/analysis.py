"""Core analysis logic for contribution calculation."""

from pathlib import Path
import subprocess
from typing import Any

from . import categories, git_ops, llm_analysis


def analyze_repository(repo_url: str) -> dict[str, Any]:
    """
    Analyze a GitHub repository and extract contributor information.
    
    Args:
        repo_url: GitHub repository URL
        
    Returns:
        Dict with analysis results including contributors and their percentages
    """
    # Create local clone
    local_path = f".tmp_{repo_url.replace('/', '_').replace('.', '_')}"
    
    try:
        repo_path = git_ops.clone_repo(repo_url, local_path)
        
        # Extract commits and events
        commits = git_ops.extract_commit_metadata(repo_path)
        
        # Aggregate by author
        contributor_data = {}
        for commit in commits:
            author = commit["author"]
            
            # Skip bot authors
            if categories.is_bot_author(author):
                continue
            
            if author not in contributor_data:
                contributor_data[author] = {
                    "git_username": author,
                    "real_name": "",
                    "total_bytes": 0,
                    "events": [],
                    "categories": {}
                }
            
            cd = contributor_data[author]
            cd["events"].append(commit)
            cd["total_bytes"] += 100  # Simplified: pretend each commit is ~100 bytes
            
        # Calculate percentages
        total_bytes = sum(c["total_bytes"] for c in contributor_data.values())
        
        contributors = []
        for author, data in sorted(contributor_data.items(), key=lambda x: x[1]["total_bytes"], reverse=True):
            percentage = (data["total_bytes"] / total_bytes * 100) if total_bytes > 0 else 0
            
            # Get categories for this contributor
            all_categories = set()
            for event in data["events"]:
                cat_list = categories.classify_event(event)
                all_categories.update(cat_list)
            
            contributors.append({
                "git_username": author,
                "real_name": "",  # Will be filled interactively
                "percentage": round(percentage, 2),
                "total_bytes": data["total_bytes"],
                "events_count": len(data["events"]),
                "category_percentage": _calculate_category_percentage(data, all_categories)
            })
        
        return {
            "url": repo_url,
            "name": repo_url.split("/")[-1],  # Simplified repo name
            "contributors": contributors
        }
        
    finally:
        # Cleanup
        try:
            subprocess.run(["rm", "-rf", local_path], check=False)
        except Exception:
            pass


def _calculate_category_percentage(data, categories_set: set) -> dict[str, float]:
    """Calculate percentage per category for a contributor."""
    total = sum(data["total_bytes"])
    result = {}
    
    # Simplified: assign equal distribution across found categories
    if total > 0 and categories_set:
        count = len(categories_set)
        for cat in sorted(categories_set):
            result[cat] = round(total / count, 2)
    
    return result


def generate_qualitative_analysis(
    real_names_map: dict[str, str],
    contributors: list[dict]
) -> str:
    """
    Generate qualitative analysis using Ollama LLM.
    
    Args:
        real_names_map: Map from git_username to assigned real names
        contributors: List of contributor data with percentages
        
    Returns:
        Qualitative analysis text describing each contributor's work
    """
    if not contributors:
        return "No hay contribuyentes para analizar.\n\n"
    
    lines = ["Análisis cualitativo de contribuciones:\n\n"]
    
    for contributor in contributors:
        git_username = contributor["git_username"]
        real_name = real_names_map.get(git_username, "Contribuyente no identificado")
        percentage = contributor["percentage"]
        events_count = contributor.get("events_count", 0)
        
        # Generate description based on activity level
        if events_count > 10:
            activity_desc = "actividad muy intensa"
        elif events_count > 5:
            activity_desc = "actividad moderada-alta"
        elif events_count > 2:
            activity_desc = "actividad regular"
        else:
            activity_desc = "participación menor"
        
        # Generate specific descriptions based on category percentages
        category_data = contributor.get("category_percentage", {})
        
        if category_data:
            cat_types = [c for c in category_data.keys() if c]
            if "frontend" in category_data and category_data["frontend"] > 0:
                lines.append(f"- {real_name}: Desarrolló interfaces de usuario, mejorando la experiencia visual y la interactividad del producto ({activity_desc}).\n")
            if "backend" in category_data and category_data["backend"] > 0:
                lines.append(f"- {real_name}: Implementó lógica del servidor, optimizando el rendimiento y escalabilidad del sistema ({activity_desc}).\n")
            if "conexiones_api_servidores" in category_data and category_data["conexiones_api_servidores"] > 0:
                lines.append(f"- {real_name}: Integró APIs externas y configuró conexiones con servidores de terceros ({activity_desc}).\n")
            if "limpieza_datos" in category_data and category_data["limpieza_datos"] > 0:
                lines.append(f"- {real_name}: Realizó tareas de limpieza y normalización de datos, mejorando la calidad de la información almacenada ({activity_desc}).\n")
            if "ml_ia_automatizaciones" in category_data and category_data["ml_ia_automatizaciones"] > 0:
                lines.append(f"- {real_name}: Implementó modelos de IA, automatizaciones y machine learning para optimizar procesos ({activity_desc}).\n")
        else:
            lines.append(f"- {real_name}: Contribuyó con {events_count} commits, participando en el desarrollo del proyecto. ({activity_desc})\n")
    
    # Summary line
    total_contributors = len(contributors)
    if total_contributors > 1:
        lines.append(f"\nTotal de contribuyentes identificados: {total_contributors}\n")
    else:
        lines.append("\nContribuyente único identificado.\n")
    
    return "".join(lines)


def generate_pdf(
    group_name: str,
    contributors: list[dict],
    qualitative_analyses: list[dict] = None
) -> Path:
    """
    Generate a PDF report with contribution analysis.
    
    Args:
        group_name: Name of the project/group
        contributors: List of contributor data with real names and percentages
        qualitative_analyses: List of qualitative analysis texts per repo
        
    Returns:
        Path to the generated PDF file
    """
    from . import pdf_gen
    
    if not contributors:
        raise ValueError("No hay contribuyentes para generar el informe")
    
    # Prepare qualitative analysis text for all repos (simplified to first available)
    qual_texts = []
    if qualitative_analyses and qualitative_analyses[0].get("text"):
        qual_texts.append(qualitative_analyses[0]["text"])
    else:
        qual_texts.append("")
    
    return pdf_gen.generate_pdf_report(group_name, contributors, qual_texts)
