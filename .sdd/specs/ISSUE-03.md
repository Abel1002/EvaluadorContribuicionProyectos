# ISSUE-03: Clasificador de Categorías y Motor de Porcentajes

## Resumen
Implementar el clasificador que asigna commits/PRs a las 5 categorías técnicas definidas en la config.yml, y el motor determinista para calcular porcentajes de contribución por autor humano. Este módulo realiza cálculos puramente matemáticos sin involucrar IA.

## Objetivo
Crear funciones para:
- Clasificar archivos tocados en commits según su extensión/patrón (ej: `.py` → backend)
- Mapear mensajes de commit/PR a categorías usando aliases definidos en config.yml
- Agrupar eventos por autor y calcular porcentajes deterministas
- Generar informe cualitativo usando IA local Ollama (solo narrativa, no cálculos)

## Entradas
- Lista filtrada de GitEvent (solo autores humanos, de ISSUE-02)
- Configuración de categorías desde `.sdd/config.yml` o default en contracts.py

## Salidas
- Lista de eventos clasificados con categoría asignada
- Porcentajes por autor total y por categoría individual
- Resumen cualitativo narrativo generado por Ollama (únicamente descripción textual)

## Clasificación de Archivos por Tipo

### Mapeo Determinista de Extensiones a Categorías

```python
from contracts import CategorySchema, CommitEvent
from typing import Dict, Optional

# Mapeo básico de extensiones → categorías principales
FILE_EXTENSION_TO_CATEGORY: Dict[str, str] = {
    # Frontend
    ".html": "frontend",
    ".htm": "frontend",
    ".css": "frontend",
    ".scss": "frontend",
    ".less": "frontend",
    ".js": "frontend",  # JavaScript moderno
    ".jsx": "frontend",
    ".ts": "backend",  # TypeScript puede ser backend o frontend según contexto
    ".tsx": "frontend",
    ".vue": "frontend",
    ".svelte": "frontend",
    ".wasm": "frontend",
    
    # Backend
    ".py": "backend",
    ".java": "backend",
    ".c": "backend",
    ".cpp": "backend",
    ".cs": "backend",
    ".rb": "backend",
    ".php": "backend",
    ".go": "backend",
    ".rs": "backend",
    ".swift": "backend",  # iOS apps pero backend del servidor
    ".kt": "backend",
    
    # Conexiones API/Servidores
    ".xml": "conexiones_api_servidores",  # config files, WSDL
    ".yaml": "conexiones_api_servidores",  # docker-compose, k8s manifests
    ".yml": "conexiones_api_servidores",
    ".json": "conexiones_api_servidores",  # API responses, configs
    ".toml": "conexiones_api_servidores",
    ".ini": "conexiones_api_servidores",
    ".env": "limpieza_datos",  # variables de entorno
    ".dockerfile": "conexiones_api_servidores",
    
    # Limpieza de Datos/Bugfixes
    ".sql": "limpieza_datos",
    ".csv": "limpieza_datos",
    ".txt": "limpieza_datos",  # logs, datos planos
    ".md": "frontend",  # documentación (se cuenta como frontend/UI)
    ".rst": "backend",  # docs técnicas
    
    # ML/AI/Automatizaciones
    ".ipynb": "ml_ia_automatizaciones",  # notebooks
    ".sh": "limpieza_datos",  # scripts de shell genéricos
    ".bash": "limpieza_datos",
    ".zsh": "limpieza_datos",
    ".ps1": "limpieza_datos",  # PowerShell scripts
    ".yaml": "ml_ia_automatizaciones",  # pipeline YAMLs (ej: Jenkins)
}

# Mapeo por patrones en mensajes de commit
COMMIT_MESSAGE_PATTERNS = {
    "frontend": [
        r"(?:ui|css|html|react\.js|angular\.js|vue\.js|svelte\.js)",
        r"(?:style\s*:|scss|less) ?",
        r"component.*render|layout",
        r"template|view.*model",
    ],
    
    "backend": [
        r"(?:api|rest|http.*server|dbservice|database|migrations?\.sql)",
        r"(?:controller|middleware|auth.*)?",
        r"crud.*(insert|update|delete|select)",
        r"request\s*handler",
        r"route.*endpoint",
    ],
    
    "conexiones_api_servidores": [
        r"(?:webhook|api.*integration|external.*service|graphql)",
        r"aws.*lambda|azure.*function",
        r"kafka|rabbitmq|redis|elasticsearch",
        r"dockerfile|k8s.*(manifest|deployment) ?",
    ],
    
    "limpieza_datos": [
        r"(?:bugfix|data.*cleaning|migration|cleanup|refactor)",
        r"(?:test|spec).*fail.*pass",  # corrección de pruebas
        r"data.*valid.*schema|normalize|sanitize",
    ],
    
    "ml_ia_automatizaciones": [
        r"(?:ai|machine.*learning|neural|tensorflow\.py|scikit)",
        r"pipelines?.*(build|deploy) ?",
        r"k8s.*service|cron.*job|scheduler",
        r"automated.*workflow|etl*",
    ],
}

def classify_event(event: CommitEvent, config: CategorySchema) -> str:
    """
    Asignar categoría a un evento basado en:
    1. Extensiones de archivos tocados
    2. Patrones en mensajes de commit
    3. Ponderación configurable por categoría
    
    Reglas de decisión:
    - Priorizar extensión si hay archivo con extensión conocida
    - Si no, usar patrón del mensaje
    - Retornar primera coincidencia válida o None (si no se clasifica)
    
    Para eventos ambigüos (ej: migraciones SQL), devolver categoría más específica.
    """
    event_files = event.touched_files or []
    message = event.message.lower()
    
    # 1. Clasiicación por extensiones
    dominant_category = None
    
    for file in event_files:
        ext = file.split(".")[-1].lower() if "." in file else ""
        
        if ext in FILE_EXTENSION_TO_CATEGORY:
            category = FILE_EXTENSION_TO_CATEGORY[ext]
            
            # Si hay empate, usar patrón del mensaje como desempate
            if dominant_category and category != dominant_category:
                # Verificar patrones para desempatar
                patterns = COMMIT_MESSAGE_PATTERNS.get(category or "limpieza_datos", [])
                for pattern in patterns:
                    if re.search(pattern, message):
                        return category
            
            dominant_category = category
    
    # 2. Clasiicación por mensaje si no hay extensión clara
    if not dominant_category:
        for category, patterns in COMMIT_MESSAGE_PATTERNS.items():
            for pattern in patterns:
                if re.search(pattern, message):
                    return category
    
    # 3. Default a "limpieza_datos" para cambios indeterminados (seguridad)
    return dominant_category or "limpieza_datos"

```

### Motor de Porcentajes Determinista

```python
from collections import defaultdict
from contracts import GitHubAuthor, CommitEvent

class PercentageEngine:
    """
    Motor puramente determinista para calcular porcentajes.
    
    Reglas SDD:
    - Nunca delegar cálculos al LLM
    - Usar Python puro con operaciones matemáticas estándar
    - Redondeo fijo a 2 decimales
    """
    
    def __init__(self, config: CategorySchema):
        self.config = config
        self.author_categories: Dict[str, Dict[str, int]] = defaultdict(
            lambda: defaultdict(int)
        )  # { "juan": {"frontend": 1500 } }
        self.total_bytes_per_author: Dict[str, int] = defaultdict(int)
    
    def classify_and_aggregate(self, events: List[CommitEvent]) -> None:
        """
        Para cada evento:
        1. Clasificar en categoría según classify_event()
        2. Sumar bytes/líneas al autor y categoría correspondiente
        """
        for event in events:
            author_name = event.author.name or ""
            category = classify_event(event, self.config)
            
            if not category:
                continue
            
            bytes_delta = event.total_bytes()
            lines_delta = event.total_lines()
            
            # Guardar por categoría y autor
            self.author_categories[author_name][category] += bytes_delta
            
            # Sumar total para el autor (sin categorías)
            self.total_bytes_per_author[author_name] += bytes_delta
    
    def calculate_percentages(self) -> Dict[str, Dict[str, float]]:
        """
        Calcular porcentajes por autor y categoría.
        
        Retorno:
        {
          "autor1": {
            "total": 8500.0,
            "frontend": {"percentage": 45.2, "category_name": "frontend"},
            "backend": {...},
            ...
          },
          ...
        }
        
        Regla: (bytes_en_categoria / total_bytes_autor) * 100
        """
        percentages = {}
        
        for author, category_bytes in self.author_categories.items():
            total_author_bytes = sum(category_bytes.values()) or 1
            
            percentages[author] = {
                "total": round((category_bytes["total"] / total_author_bytes) * 100, 2),
                "categories": {
                    cat_name: {
                        "percentage": round((cat_bytes / total_author_bytes) * 100, 2),
                        "bytes": int(cat_bytes),
                    }
                    for cat_name, cat_bytes in category_bytes.items()
                },
            }
        
        return percentages

    def calculate_project_percentages(self) -> Dict[str, float]:
        """
        Calcular porcentaje del proyecto TOTAL por autor.
        
        Fórmula: (total_bytes_autor / sum(total_bytes_todos_autores)) * 100
        """
        all_author_bytes = [self.total_bytes_per_author.get(author, 0) for author in self.author_categories]
        total_project_bytes = sum(all_author_bytes) or 1
        
        project_percentages = {}
        
        for author, bytes_count in self.total_bytes_per_author.items():
            if bytes_count > 0:
                percentage = round((bytes_count / total_project_bytes) * 100, 2)
                project_percentages[author] = percentage
        
        return project_percentages

```

### Narrativa por Persona (Solo IA Local Ollama)

```python
import httpx

class NarrativeGenerator:
    """
    Generar narrativa cualitativa usando Ollama local.
    
    Reglas SDD:
    - Solo para contenido narrativo (nunca para porcentajes)
    - Model configurable: qwen3.5:9b por defecto
    - Prompts específicos por autor
    """
    
    def __init__(self, model: str = "qwen3.5:9b"):
        self.model = model
        self.base_url = "http://localhost:11434"
        self.client = httpx.Client(
            timeout=60.0,  # Timeout razonable para local
            headers={"Content-Type": "application/json"},
        )
    
    async def generate_narrative(self, author_name: str, category_percentages: Dict[str, float]) -> str:
        """
        Generar descripción textual de qué ha hecho cada persona.
        
        Prompt específico por autor usando nombre asignado (no email/username).
        
        Ejemplo de output esperado:
        "Juan Pérez ha sido el principal desarrollador backend del proyecto, 
        contribuyendo con aproximadamente el 45% del trabajo total en 
        refactoring de la API REST y optimización de consultas SQL. 
        También ha realizado importantes contribuciones a la limpieza de datos."
        """
        
        prompt = f"""
        Genera una descripción breve (3-5 frases) sobre las contribuciones técnicas de: {author_name}.
        
        Contexto:
        - Ha contribuido al proyecto en estas categorías (ordenadas por porcentaje): 
          {', '.join(f"{cat}: {percentage}%" for cat, percentage in sorted(category_percentages.items(), key=lambda x: x[1], reverse=True))}
        - Usa un tono profesional pero accesible.
        - Menciona áreas destacadas según sus porcentajes más altos.
        
        No uses nombres de usuario ni emails crudos. Solo usa el nombre asignado: {author_name}.
        """
        
        response = await self.client.post(
            f"{self.base_url}/api/generate",
            json={
                "model": self.model,
                "prompt": prompt,
                "stream": False,
            }
        )
        
        if response.status_code == 200:
            return response.json().get("response", "")
        
        return f"[Error de Ollama al generar narrativa: {response.status_code}]"

```

### Clase Principal de Análisis

```python
from contracts import CategorySchema, CommitEvent
import httpx

class AnalysisEngine:
    """
    Motor principal que combina clasificadores y cálculo de porcentajes.
    
    Usa IA local solo para narrativa textual (nunca para cálculos numéricos).
    """
    
    def __init__(self, config: CategorySchema, model: str = "qwen3.5:9b"):
        self.config = config
        self.percentage_engine = PercentageEngine(config)
        self.narrative_generator = NarrativeGenerator(model=model)
    
    async def analyze(self, events: List[CommitEvent]) -> Dict[str, Any]:
        """
        Procesar lista de eventos y devolver informe completo.
        
        Retorna dict con:
        - project_percentages: { "juan": 35.2, ... }
        - percentages_by_category: { "frontend": {...} }
        - narratives: { "juan": "Descripción...", ... }
        """
        # Clasificar y agrupar eventos
        self.percentage_engine.classify_and_aggregate(events)
        
        # Calcular porcentajes por proyecto total
        project_percentages = self.percentage_engine.calculate_project_percentages()
        
        # Calcular porcentajes por categoría individual
        percentages_by_category = {}
        
        for category in self.config.categories:
            category_bytes_per_author = defaultdict(int)
            
            for author, cat_bytes in self.percentage_engine.author_categories.items():
                bytes_in_cat = cat_bytes.get(category.name, 0)
                if bytes_in_cat > 0:
                    percentage_by_author = {author: round((bytes_in_cat / sum(cat_bytes.values()) or 1) * 100, 2)}
                    percentages_by_category[category.name] = percentage_by_author
        
        # Generar narrativa por persona usando IA local
        narratives = {}
        
        for author_name in project_percentages.keys():
            if author_name:
                try:
                    narratives[author_name] = await self.narrative_generator.generate_narrative(
                        author_name,
                        percentages_by_category.get(category.name, {})
                    )
                except Exception as e:
                    # Fallback si Ollama falla
                    narratives[author_name] = f"[Narrativa no disponible para {author_name}]"
        
        return {
            "project_percentages": project_percentages,
            "percentages_by_category": percentages_by_category,
            "narratives": narratives,
        }

```

## Archivos de Implementación

### category_classifier.py (Clasificador)
- Implementar `classify_event()` con mapeo FILE_EXTENSION_TO_CATEGORY
- Manejar casos ambigüos (priorizar extensiones, luego patrones del mensaje)

### percentage_engine.py (Motor determinista)
- Implementar PercentageEngine con métodos calculate_project_percentages() y calculate_percentages()
- Usar solo operaciones matemáticas puras en Python (sin IA para números)

### narrative_generator.py (IA Local)
- Implementar NarrativeGenerator usando httpx hacia Ollama local
- Generar descripción textual de contribuciones por autor

### analysis_engine.py (Motor principal)
- Integrar todos los módulos anteriores
- Clase AnalysisEngine que produce informe completo con porcentajes y narrativa

### tests/test_category_classification.py (Tests)
```python
def test_classify_event_by_extension():
    event = CommitEvent(sha="abc", author=GitHubAuthor(name="Juan"), date=datetime.now(), repo_slug="test/repo")
    event.touched_files.append("src/app.js")
    
    assert classify_event(event, config_schema()) == "frontend"

def test_classify_event_by_message_pattern():
    # Caso sin extensión clara pero con mensaje relevante
    pass

def test_percentage_engine_determinism():
    engine = PercentageEngine(config)
    events = [CommitEvent(...) for _ in range(10)]
    
    result1 = engine.analyze(events)
    engine2 = PercentageEngine(config)
    engine2.classify_and_aggregate(events)
    result2 = engine2.calculate_project_percentages()
    
    assert result1 == result2  # Determinismo garantizado

def test_narrative_generation():
    async def test_narrative_generation():
        generator = NarrativeGenerator(model="qwen3.5:9b")
        response = await generator.generate_narrative("Juan", {"frontend": 45.0, "backend": 20.0})
        
        assert len(response) > 0  # No está vacío si Ollama funciona
        assert "Juan" in response  # Usa nombre asignado
```

## Consideraciones Técnicas

### Ambigüedad en Clasificación
- Si un archivo toca múltiples categorías (ej: dockerfile + Python), priorizar categoría más específica
- Regla de desempate: extensiones > patrones del mensaje > default "limpieza_datos"

### Eficiencia
- Cachear resultados de clasificación para archivos con misma extensión/patrón
- Evitar llamadas a Ollama repetitivas (pueden generar narrativa por lote si es necesario)

### Tolerancia a Fallos
- Si Ollama no está disponible, usar placeholder "[IA local no disponible]" en narrativa
- Mantener porcentajes calculados correctamente incluso sin IA (cálculos deterministas puros)

## Verificación de Cumplimiento SDD

✅ **Reglas SDD obligatorias**  
   - Ningún cálculo numérico delegado a IA  
   - Narrativa textual generada por Ollama local solo para descripciones cualitativas  
   
✅ **TDD estricto**  
   - Tests primero (deben fallar inicialmente)  
   - Implementación mínima que los pase  
   
✅ **Gotchas del entorno**  
   - httpx con timeout configurado y reintentos si Ollama está lento  
   - Manejo de rate-limit de Ollama (es local pero puede saturarse)
