"""LLM-based qualitative analysis using Ollama local inference."""

import httpx
from . import categories


async def generate_qualitative_analysis(
    real_names_map: dict[str, str],
    contributors: list[dict]
) -> str:
    """
    Generate qualitative text describing what each contributor did.
    
    Uses Ollama for local inference (non-deterministic), but all calculations
    are deterministic in Python.
    
    Args:
        real_names_map: Mapping from git username to assigned real name
        contributors: List of contributor data
        
    Returns:
        Qualitative analysis text string
    """
    # Check if Ollama is available and model is loaded
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            # Check if model exists
            response = await client.get("http://localhost:11434/api/tags")
            if response.status_code == 200:
                models = [m["name"] for m in response.json().get("models", [])]
                
                # Try to get qualitative analysis from model
                prompt = generate_llm_prompt(contributors, real_names_map)
                
                try:
                    response = await client.post(
                        "http://localhost:11434/api/generate",
                        json={
                            "model": "qwen3.5:9b",
                            "prompt": prompt,
                            "stream": False
                        }
                    )
                    
                    if response.status_code == 200:
                        result = response.json()
                        return result.get("response", "") or ""
                    
                except Exception:
                    # Model error, fall back to default text
                    pass
    except Exception:
        pass
    
    # Return default deterministic text if LLM fails
    return generate_default_qualitative_text(contributors)


def generate_llm_prompt(
    contributors: list[dict],
    real_names_map: dict[str, str]
) -> str:
    """Generate prompt for LLM to write qualitative analysis."""
    
    # Build contributor descriptions with assigned names
    lines = ["Análisis de contribución técnica para el siguiente grupo de trabajo."]
    
    for i, contrib in enumerate(contributors, 1):
        name = real_names_map.get(contrib["git_username"], 
                                 contrib.get("real_name", contrib.get("git_username")))
        pct = f"{contrib.get('percentage', 0):.1f}%"
        
        lines.append(f"\n{i}. {name}: {pct}")
        lines.append(f"   - Archivos modificados: {len(contrib.get('events', []))}")
    
    lines.append("\nEscribe un análisis cualitativo breve describiendo:")
    lines.append("- El tipo de trabajo realizado por cada persona")
    lines.append("- Categorías detectadas en sus commits (frontend, backend, API, etc.)")
    lines.append("- Un resumen profesional de su contribución")
    lines.append("\nFormato esperado: texto descriptivo en español sin formato especial.")
    
    return "\n".join(lines)


def generate_default_qualitative_text(
    contributors: list[dict]
) -> str:
    """Generate default deterministic text when LLM is unavailable."""
    
    lines = ["Análisis de contribuciones al proyecto:".]
    
    for i, contrib in enumerate(contributors, 1):
        name = contrib.get("real_name") or contrib.get("git_username", f"Contribuyente {i}")
        pct = contrib.get("percentage", 0)
        events_count = len(contrib.get("events", []))
        
        # Simplified: assign categories deterministically based on event count
        category_text = "desarrollo general del proyecto"
        if events_count > 3:
            category_text = "múltiples mejoras y actualizaciones al código fuente"
        elif events_count == 0:
            category_text = "revisión y revisión de código"
        
        lines.append(f"\n- {name} ({pct:.1f}%):")
        lines.append(f"  {category_text}")
    
    return "\n".join(lines)
