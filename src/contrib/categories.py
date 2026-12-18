"""Category classification based on file patterns and commit messages."""

from pathlib import Path
from typing import Optional


# Load categories from .sdd/categ.yaml if available, else use defaults
CATALOG_FILE = Path(__file__).parent.parent / ".sdd" / "categ.yaml"


def load_config() -> dict:
    """Load category configuration from YAML file."""
    try:
        import yaml
        if CATALOG_FILE.exists():
            with open(CATALOG_FILE, "r", encoding="utf-8") as f:
                return yaml.safe_load(f)
    except ImportError:
        pass
    except Exception:
        pass
    return {"categories": [], "bots": []}


def _get_category_rules() -> dict:
    """Return file-pattern to category mapping."""
    config = load_config()
    categories = set(config.get("categories", ["frontend", "backend", "conexiones_api_servidores", "limpieza_datos", "ml_ia_automatizaciones"]))
    
    # Define filename patterns per category
    rules = {
        "frontend": [
            r"\.(html|css|js|ts|jsx|tsx)$",
            r"(^|/)(index)\.html$",
            r"\.(vue|svelte)$",
        ],
        "backend": [
            r"\.(py|rb|php|go|java|c|cpp|h)$",
            r"^Dockerfile$",
            r"(^|/)Dockerfile[^.]$",
            r"\.(sh|bash)$",
            r"(^|/)(requirements\.txt|setup\.py|pom\.xml|package\.json)$",
        ],
        "conexiones_api_servidores": [
            r"^api[_-]?config\.",
            r"\.(yaml|yml)$",
            r"(^|/)nginx[._-]?conf",
            r"(^|/)docker[-_]?compose",
            r"^\.(env|gitignore)$",
            r"(^|/)(k8s|helm)[^/]?",
        ],
        "limpieza_datos": [
            r"(^|/)data(/|$)",
            r"\.(csv|sql)$",
            r"(^|/)(migrate|schema|fixtures)[-_.]",
        ],
        "ml_ia_automatizaciones": [
            r"\.(pkl|h5|pt|onnx)$",
            r"(^|/)model[_-]",
            r"(^|/)(train|pipeline|infer)[^-].*",
            r"(^|/)(agent|automatizaciones)[-_.]",
        ],
    }
    return {"categories": categories, "rules": rules}


def classify_event(event: dict) -> list[str]:
    """
    Classify event files into categories.
    
    Args:
        event: Dict with 'files' (list of paths) and optionally 'message'.
        
    Returns:
        List of category names, up to 1 match per file, max 1 unique category.
    """
    rules = _get_category_rules()
    messages = event.get("message", "")
    files = event.get("files", [])
    
    if not files:
        # No files changed -> no category
        return []
    
    message_lower = messages.lower()
    
    # Check message for keywords first (e.g., "add feature X")
    msg_categories = set()
    for cat in rules["categories"]:
        for keyword in ["frontend", "backend", "api", "server", "data", "clean", 
                        "ml", "ai", "automation", "neural", "model", "train"]:
            if keyword in message_lower:
                msg_categories.add(cat)
    
    # Then check file patterns
    file_categories = set()
    for filepath in files:
        rules_dict = rules["rules"]
        for category, patterns in rules_dict.items():
            for pattern in patterns:
                import re
                if re.search(pattern, str(filepath), re.IGNORECASE):
                    file_categories.add(category)
    
    # Combine message and file categories, pick one
    all_cats = msg_categories | file_categories
    
    if all_cats:
        # Return first category alphabetically for determinism
        return sorted(all_cats)[0:1]
    
    return list(all_cats)[:1]


def is_bot_author(author_name: str) -> bool:
    """Check if author name matches known bot patterns."""
    config = load_config()
    bots = [b.lower().strip() for b in config.get("bots", [])]
    return author_name.lower() in bots
