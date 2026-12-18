# ISSUE-02: Ingesta GitHub API, Clonado Local y Detector de Bots/IA

## Resumen
Implementar la extracción de commits, PRs y eventos push desde repositorios GitHub. Incluye clonado local seguro con `subprocess` (lista de argumentos), validación de URLs, manejo de tokens OAuth si es necesario, y detección precisa de autores bots usando los patrones definidos en ISSUE-01.

## Objetivo
Crear módulos para:
- Validar y clonar repositorios GitHub (nuevos o existentes)
- Extraer commits (`git log`), PRs (`git fetch + gh pr view` o equivalente) y eventos push
- Detecar automáticamente autores bots usando regex de ISSUE-01
- Guardar datos crudos en memoria antes del análisis cualitativo

## Entradas
- URLs GitHub (ej: `https://github.com/example/repo-one.git`)
- Token GitHub opcional (`--github-token <TOKEN>`)
- Ruta de caché local (default: `./cache/<slug>/`)

## Salidas
- Directories en `./cache/` con clones Git completos
- Lista de eventos extraídos:
  - CommitEvent (sha, author, date, message)
  - PullRequestEvent (número, título, estado, sha de merge)
  - PushEvent (si hay eventos push relevantes)
- Objetos Pydantic con autores ya validados contra la lista de bots

## Flujo de Ingesta por Repositorio

### FASE 1: Validación y Clonación

#### 1. Normalizar URL GitHub
```python
def normalize_github_url(url: str) -> tuple[str, str]:
    """
    Extraer el slug del repo (ej: 'example/repo-one') desde cualquier URL válida.
    Devuelve (slug, full_path).
    
    Ejemplos:
    - "https://github.com/example/repo.git" → ("example/repo", "./cache/example-repo")
    - "https://github.com/OWNER/Repo.git" → ("owner/repo", "./cache/owner-repo-lower")
    """
    import re
    
    slug_pattern = r"github\.com/(.+?)/([^.]+?)"
    match = re.search(slug_pattern, url)
    
    if match:
        owner = match.group(1).lower()
        name = match.group(2).replace(".git", "").lower()
        return f"{owner}/{name}", f"./cache/{owner}-{name}"
    
    raise ValueError(f"URL no válida para GitHub: {url}")

#### 2. Clonar o Actualizar Localmente
```python
from subprocess import run as subprocess_run, check_output

def clone_or_fetch(repo_path: str, is_clone_needed: bool) -> None:
    """
    Clonar repo si no existe, o hacer fetch + reset --hard al origen.
    
    Usar siempre subprocess con lista de argumentos (nunca shell=True).
    Path absoluto para evitar problemas en Windows.
    """
    if is_clone_needed:
        # Clonado inicial desde remoto
        cmd = [
            "git",
            "-C", repo_path,
            "clone",
            "--quiet",
            "--no-checkout",  # No checkout completo hasta confirmar autor
            normalize_github_url(url)[0],  # slug del repo
        ]
        subprocess_run(cmd)
        
    else:
        # Actualizar desde remoto (ya existe localmente)
        cmd = [
            "git", "-C", repo_path,
            "fetch", "origin",
        ]
        subprocess_run(cmd)
        
        # Hard reset para obtener estado actual
        cmd = [
            "git", "-C", repo_path,
            "reset", "--hard", "origin/main"
        ]
        subprocess_run(cmd)

#### 3. Extraer Commits y PRs

Para cada evento:

```python
def extract_commits(repo_path: str, author_filter: Optional[str] = None) -> List[CommitEvent]:
    """
    Extraer todos los commits del repo actualizado.
    
    Usar: git log --format=format:%H|%an|%ae|%ad|%s para cada commit.
    
    Retornar lista de CommitEvent (ya validados contra bot-detection).
    """
    commits_raw = []
    
    try:
        # Formato Git estándar
        output = subprocess_run([
            "git", "-C", repo_path,
            "log", "--format=format:%H|%an|%ae|%ad|%s"
        ], capture_output=True, text=True).stdout
        
        for line in output.strip().split("\n"):
            if not line:
                continue
                
            sha, author_name, email, date_str, message = line.split("|", maxsplit=4)
            
            # Validar con GitHub API si es PR (opcional para eficiencia)
            is_pr_commit = f"[pull #{pr_number}]" in message.lower()
            
            if is_pr_commit:
                commit_event = CommitEvent(
                    sha=sha,
                    author=GitHubAuthor(name=author_name, email=email),
                    date=datetime.fromisoformat(date_str.replace("Z", "+00:00")),
                    repo_slug="example/repo",
                    message=message,
                    touched_files=["PR-merged"],
                )
            
            commits_raw.append(commit_event)
    
    except subprocess_run.TimeoutExpired:
        # Timeout en repos muy grandes
        pass
    
    return commits_raw

def extract_pull_requests(repo_path: str, token: Optional[str] = None) -> List[PullRequestEvent]:
    """
    Extraer PRs desde el repo clonado.
    
    Opciones:
    - Usar `git remote get-url origin` + `gh api /repos/OWNER/REPO/pulls?state=closed` si hay token
    - Alternativa sin API: extraer SHA de merge commit y usar gh pr view
    
    Retornar lista de PullRequestEvent con estado (opened/closed/merged).
    """
    # Implementación usando gh CLI o requests directo a GitHub API
    prs_raw = []
    
    try:
        # Ejemplo con gh CLI (requiere instalación previa)
        cmd = ["gh", "pr", "view", "--json", "title,number,state,mergeCommitSha"]
        output = subprocess_run(cmd, capture_output=True, text=True).stdout
        
        for pr_line in output.strip().split("\n"):
            # Parsear JSON de gh api
            pass
            
    except Exception:
        # Fallback si gh CLI no está disponible
        pass
    
    return prs_raw
```

### FASE 2: Detección de Autores Bots (Pós-Extracción)

Después de extraer todos los eventos, aplicar filtro de bots:

```python
from contracts import GitHubAuthor, BOT_PATTERNS

def is_bot_author(author_name: str) -> bool:
    """
    Determinar si un autor es bot/IA usando patrones de ISSUE-01.
    
    Reglas:
    1. Si author.name está vacío (ya filtrado en contracts.py) → True
    2. Comparar contra BOT_PATTERNS con regex case-insensitive
    """
    import re
    
    if not author_name or not author_name.strip():
        return True
    
    name_lower = author_name.lower().strip()
    
    for pattern in BOT_PATTERNS:
        if re.search(pattern, name_lower, re.IGNORECASE):
            return True
    
    return False

def filter_events_for_human_authors(events: List[GitEvent], config: CategorySchema) -> List[GitEvent]:
    """
    Filtrar eventos para mantener solo aquellos con autores humanos.
    
    Retornar lista filtrada de GitEvent (excluyendo commits/PRs de bots).
    """
    filtered_events = []
    
    for event in events:
        if not is_bot_author(event.author.name):
            filtered_events.append(event)
    
    return filtered_events

# Ejemplo de uso conjunto
all_events = [CommitEvent(...), PullRequestEvent(...)]
human_authors_only = filter_events_for_human_authors(all_events, config)
```

## Archivos de Implementación

### github_ingestion.py (Módulo principal de ingestión)
- Normalización de URLs GitHub
- Clonado local con `subprocess` en lista
- Extracción de commits y PRs
- Integración con detector de bots desde contracts.py

### cache_manager.py (Gestor de caché)
- Crear directores en `./cache/<slug>/`
- Verificar estado actual del repo (local vs remoto)
- Manejar errores de clonación fallidos

### bot_detection_service.py (Detector de bots)
- Implementar lógica `is_bot_author()` usando regex de BOT_PATTERNS
- Cargar lista adicional de bots desde `.sdd/config.yml` si existe
- Exponer método `exclude_bot_authors(events: List[GitEvent]) -> List[GitEvent]`

### tests/test_github_ingestion.py (Tests)
```python
import respx
from pathlib import Path
import tempfile

def test_normalize_github_url():
    assert normalize_github_url("https://github.com/user/repo.git") == ("user/repo", "./cache/user-repo")

def test_clone_or_fetch_logic(respx_mock):
    # Simular fetch exitoso y verificar que no intenta reclonar completo
    pass

def test_extract_commits_parsing():
    # Test parsing de formato git log
    pass

def test_is_bot_author_detection():
    assert is_bot_author("dependabot[bot]") == True
    assert is_bot_author("John Doe") == False
    assert is_bot_author("CLAude-bot-123") == True  # Coincide con patrón
```

## Consideraciones Técnicas

### Manejo de Tolerancia a Fallos
- Clonación incompleta: guardar estado parcial y reintentar
- Token GitHub expirado: capturar error y pedir nuevo token al usuario
- Repositorio privado sin token: mostrar error claro y requerir autenticación

### Eficiencia
- No extraer todos los commits históricos si el repo es >10k (configurable)
- Usar `--since=<fecha>` para limitar ventana de tiempo analizada
- Procesar repos en orden secuencial para evitar saturación del sistema

### Determinismo
- Orden cronológico de eventos garantizado (`git log --reverse` si necesario)
- Mismo input siempre produce mismo output (sin IA en este paso)

## Verificación de Cumplimiento SDD

✅ **0. Estado del repositorio**  
   - Repositorio verde, sin historia previa  
   
✅ **1. Propósito de la aplicación**  
   - Extraer commits/PRs y detectar autores humanos vs bots  
   
✅ **2. Stack tecnológico fijo**  
   - Python 3.12+, subprocess con lista (no shell=True)  
   - Pydantic v2 para contratos, typer+rich para CLI interactivo  
   
✅ **4. Gotchas verificados del entorno**  
   - Usar `python -m uv` (uv no está en PATH)  
   - Ruta absoluta para repos con espacios en nombre  
   
✅ **5. Flujo de trabajo**  
   - Escribir spec → Tests que fallen → Implementación mínima  
   - Ruff check . → pytest → python -m uv run --project .
