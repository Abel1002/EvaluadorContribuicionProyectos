# Producto: repo-contrib-pdf - Análisis de Contribución de Trabajo

## Resumen Ejecutivo

CLI interactiva 100% local en Python que analiza repositorios de GitHub y genera informes PDF de contribución de trabajo usando IA local (Ollama). Cumple estrictamente con las reglas SDD: especificación aprobada antes del código, TDD estricto, granularidad atómica.

---

## 1. Comportamiento Visible del Usuario

### Entrada: Línea de comandos

```bash
python -m uv run --project . contrib analysis \
  --url https://github.com/example/repo-one.git \
  [--url https://github.com/example/repo-two.git] \
  [--github-token <token>] \
  [--model qwen3.5:9b]
```

### Flujo de ejecución paso a paso

#### FASE 1: Proceso del repositorio (uno por uno, secuencialmente)

1. **Validación de entrada**
   - Verifica URLs válidas
   - Clona repositorios en `./cache/<slug>/` (ej: `./cache/example-repo-one`)
   - Si ya existe localmente: `git fetch origin && git reset --hard origin/main`

2. **Extracción de datos Git**
   - Comandos exactos:
     ```bash
     # Extrae todos los commits excluyendo merges y autogenerados
     git log --pretty=format:'%H|%an|%ae|%ad' --date=iso --no-merges \
       --exclude='*lock' --exclude='*.toml.lock' --exclude='package-lock.json' \
       --exclude='dist/' --exclude='node_modules/' > ./cache/<slug>/.git-commits.log

     # Diffs por archivo con estadísticas de líneas
     git diff-tree -r --no-commit-id --color=always <sha> <next-sha> 2>/dev/null \
       | grep -vE '(^diff|^@@|^\+\+\+|^---)' > ./cache/<slug>/.git-diffs.log
     ```
   - Identifica autores humanos vs bots/IA automáticamente.

3. **Consulta API de GitHub**
   - `gh api/repositorio/pulls` con paginación para obtener todos los PRs
   - Extrae: autor, estado, títulos, archivos tocados (`files_changed`)
   - Usa `GITHUB_TOKEN` para evitar rate-limits (si está presente)

4. **Detección de contribuidores IA/Bot**
   - Patrones en nombre/email: `claude`, `copilot`, `dependabot`, `github-actions`, `pre-commit-bot`
   - Trailer Git `Co-Authored-By:`
   - Estos se excluyen de Sección 2 (categorías), pero cuentan para Sección 1 global.

#### FASE 2: Cálculos deterministas en Python puro (no LLM)

##### Sección 1: Porcentaje total del proyecto por autor

**Algoritmo:**
```python
total_lines_global = 0
for archivo in todos_los_archivos_modificados():
    estadisticas = git_diff(archivo)  # líneas añadidas, eliminadas
    total_lines_global += estadisticas.lines_added + estadisticas.lines_removed

porcentajes = {}
for autor, commits in autores_agrupados.items():
    if autor.is_bot:
        continuar  # No incluir en Sección 2
    
    lines_contribuidas_por_autor = 0
    for commit in commits.commits:
        estadisticas = commit.stats
        lines_contribuidas_por_autor += estadisticas.added + estadisticas.deleted
    
    porcentaje = (lines_contribuidas_por_autor / total_lines_global) * 100
    porcentajes[autor.username] = {
        "username": autor.username,
        "email": autor.email,
        "is_bot": autor.is_bot,
        "total_changes": lines_contribuidas_por_autor,
        "percentage": porcentaje  # Redondeado a 2 decimales
    }
```

##### Sección 2: Porcentajes por categoría técnica (5 categorías exactas)

**Categorías definidas:**
1. `frontend` — HTML, CSS, JS, TypeScript, React, Vue, Svelte, componentes
2. `backend` — Python, Node.js, Go, Rust, Java, lógica de servidor
3. `conexiones_api_servidores` — REST/GraphQL APIs, sockets, WebSockets
4. `limpieza_datos` — scripts de ETL, limpieza, migraciones de DB
5. `ml_ia_automatizaciones` — modelos ML, inferencia, automatizaciones, RPA

**Algoritmo de clasificación determinista:**
```python
# Extensiones y patrones por categoría (tabla de mapeo)
extension_categoria = {
    "frontend": [
        ".html", ".htm", ".css", ".scss", ".sass", ".less",
        ".js", ".jsx", ".ts", ".tsx", ".vue", ".svelte", ".jade",
        ".ejs", ".pug", ".wxml", ".wxss", ".svg"
    ],
    "backend": [
        ".py", ".java", ".go", ".rs", ".cs", ".php", ".rb", ".swift",
        ".kt", ".scala", ".pl", ".perl", ".groovy"
    ],
    "conexiones_api_servidores": [
        "_server.py", "_socket.js", "*-service.ts", "*api*.js", "*.gql"
    ],
    "limpieza_datos": [
        "*-clean*.py", "*-etl*.py", "*-migrate*.sql", "Dockerfile*",
        ".env*|docker-compose.yml"
    ],
    "ml_ia_automatizaciones": [
        "*.pth", "*.pt", "*.h5", "*.pb", "*.pkl", ".onnx", "*.mlmodel"
    ]
}

# Para cada archivo modificado, determina categoría dominante (si hay empate, usa orden fijo)
archivos_clasificados = []
for commit in commits:
    for archivo_modificado in commit.files:
        ruta = archivo_modificado.ruta  # ej: "src/api/routes.py"
        extensiones = [ruta.split(".")[-1] if "." in ruta else None]
        
        categorias_aplicables = []
        for categoria, extensions_vallas in extension_categoria.items():
            match = False
            for ext in extensiones + [""]:  # "" incluye todo el archivo
                if any(e in ext.lower() or e == "" and categoria in "frontend backend" for e in ["_test", "_spec"]):
                    match = True
                    
        categorias_aplicables.sort(key=lambda x: len(x))  # Prioridad por longitud (específico primero)
        if categorias_aplicables:
            archivos_clasificados.append({
                "archivo": ruta,
                "categoria": categorias_aplicables[0],
                "autor": commit.autor
            })
```

**Normalización de porcentajes en categorías:**
```python
# Total líneas por categoría
total_por_categoria = {}
for archivo_clasificado in archivos_clasificados:
    categoria = archivo_clasificado.categoria
    autor = archivo_clasificado.autor
    
    if autor.is_bot:
        # Bots no contribuyen a Sección 2, pero las líneas se asignan
        total_por_categoria[categoria]["total"] += (archivo.líneas_anidadas + archivo.líneas_eliminadas)
    else:
        total_por_categoria[categoria][autor.username] += (archivo.líneas_anidadas + archivo.líneas_eliminadas)

# Calcular porcentajes por persona en cada categoría (normalizados al 100% entre humanos)
porcentajes_categorias = {}
for categoria, _ in total_por_categoria.items():
    porcentaje_categoria = {
        "categoria": categoria,
        "total_líneas": sum(v for k, v in total_por_categoria[categoria].items()) if isinstance(total_por_categoria[categoria], dict) else 0
    }
    
    suma_humanos = total_por_categoria[categoria]  # Solo humanos
    total_humano = sum(v for k, v in suma_humanos.items() if isinstance(suma_humanos[k], (int, float)))
    
    for persona, lineas in suma_humanos.items():
        porcentaje_categoria[persona]["categoria_percentage"] = (lineas / total_humano) * 100

porcentajes_categorias[categoria] = porcentaje_categoria
```

#### FASE 3: Interacción con el usuario (obligatoria tras 1 repositorio)

**Salida CLI interactiva:**
```
========================================
   REPOSITORIO ANALIZADO: <nombre o URL>
========================================

Contribuidores detectados:
------------------------------
┌─────────────────┬────────────┬───────────┬────────────────┐
│ Username        │ Email      │ Tipo      │ Total changes  │
├─────────────────┼────────────┼───────────┼────────────────┤
│ john-doe        │ joh@ex.com │ humano    │ +1,234 / -567  │
│ bot-user        │ ...        │ BOT       │ +50 / -30      │
└─────────────────┴────────────┴───────────┴────────────────┘

--- Asignación de nombres ---

Asignar nombre real a cada contribuidor humano (los bots se saltarán):

  [1] john-doe → ¿Cuál es su nombre asignado?
  └─> Juan Pérez

[2] ... (sigue para los siguientes)

Nombre del grupo/proyecto: ?
└─> Equipo Alpha

=== Resumen ===
  Grupo: Equipo Alpha
  Contribuidores: Juan Pérez, María García, Carlos López
========================================
```

#### FASE 4: Análisis cualitativo con Ollama local

**Invocación a LLM:**
```bash
curl http://localhost:11434/api/generate \
  -d '{"model": "qwen3.5:9b", "prompt": "...", "stream": false}'
```

**Prompt exacto (español):**
```text
Usando los nombres asignados de contribuidores ({nombres_asignados}), 
redacta en español qué ha hecho cada persona en el proyecto, basándote estrictamente en:
- Los archivos modificados por categoría que te proporcionaré
- Las estadísticas globales (cambios totales)
- Los títulos de commits y PRs representativos

Para Juan Pérez:
  - Categoría frontend: Modificó componentes de React (+120 líneas), actualizó estilos CSS
  - Total cambios: +500 / -300
  Resumen cualitativo breve (max 2 frases): ...

Respuesta debe ser narrativa y profesional, solo nombres asignados (NUNCA usernames crudos).
```

#### FASE 5: Generación de PDF con fpdf2

**Estructura del PDF:**
- Archivo: `./reports/análisis_contribucion_<slug_grupo>_YYYYMMDD_HHMMSS.pdf` (ej: `análisis_contribucion_equipo_alpha_20261218_143022.pdf`)
- Título exacto: `Análisis contribución de trabajo (<nombre_asignado_del_grupo>)`
- Subtítulo exacto: `(Juan Pérez, María García, Carlos López)`

**Contenido por secciones:**

1. **Cabeza del documento**
   - Logo opcional (placeholder)
   - Fecha de generación
   
2. **SECCIÓN INICIAL OBLIGATORIA: Metodología y Criterios de Evaluación**
   - Bloque de texto introductorio que explica al lector:
     - **Ponderación y cálculo determinista:** Cómo se extrae la actividad real (commits locales, PRs/pushes y líneas añadidas/eliminadas excluyendo merge commits, lockfiles y binarios) y la fórmula ponderada aplicada (**70% líneas + 30% commits/PRs**).
     - **Clasificación en las 5 categorías técnicas:** Qué abarca cada una de las 5 categorías (`Frontend`, `Backend`, `Conexiones API / Servidores`, `Limpieza de datos` y `ML / IA / Automatizaciones`) y que los archivos fuera de ellas (como `README`, imágenes o configs genéricas) sí cuentan en el cálculo global pero no en el desglose por categorías.
     - **Tratamiento de contribuidores IA/Bot vs. Humanos:** Explicar claramente que en la **Sección 1 (Global)** se deja espacio visible a los contribuidores de IA/bot (como Claude o Copilot) para dar transparencia sobre cuánto código automatizado existe en el proyecto (salvo si se ejecuta con `--hide-bots`), mientras que en la **Sección 2 (Categorías)** se muestran **exclusivamente los contribuidores humanos** normalizados al 100% por categoría para reflejar el reparto real de responsabilidades dentro del equipo.
   
3. **Sección 1: Contribución global**
   ```
   ┌────────────────────────────────────────────────────┐
   │ Tabla: Porcentaje total por contribuidor           │
   ├──────────┬─────────┬────────────┬──────────────────────┤
   │ Nombre   │ Porcent. │ Cambios    │ Análisis             │
   ├──────────┼─────────┼────────────┼──────────────────────┤
   │ Juan     │ 45.2%   │ +1,234      │ Sección X           │
   └──────────┴─────────┴────────────┴──────────────────────┘
   
   [Barras visuales con fpdf2]
   
   Análisis narrativo:
   - Juan Pérez lideró el desarrollo frontend...
   ```

3. **Sección 2: Contribución por categorías** (solo humanos)
   ```
   ┌────────────────────────────────────────────────────┐
   │ Tabla: Porcentajes por categoría por contribuidor  │
   ├──────────┬─────────┬─────────┬─────────┬─────────┬─────────┤
   │ Nombre   │ Frontend│ Backend │ API     │ ML/IA   │ Total   │
   ├──────────┼─────────┼─────────┼─────────┼─────────┼─────────┤
   │ Juan     │ 80%     │ 15%     │ 2.5%    │ -       │ 97.5%   │
   └──────────┴─────────┴─────────┴─────────┴─────────┴─────────┘
   
   Desglose detallado por categoría:
   - Frontend: Juan representa el 80% de los cambios frontend (450 líneas de 562)
   ```
**Criterios de aceptación para FASE 5:**
- El archivo PDF se genera con extensión `.pdf` y sin dependencias nativas.
- La sección inicial "Metodología y Criterios de Evaluación" aparece siempre antes del contenido principal.
- Los títulos/subtítulos usan nombres asignados normalizados (sin tildes en el slug del archivo).
- El PDF es legible en cualquier visor con soporte UTF-8.

---

## 2. Especificación Completa del Comportamiento

### Entradas (CLI args)

| Parámetro | Requerido | Tipo | Descripción |
|-----------|-----------|------|-------------|
| `--url` | Sí (1+) | str | URL GitHub de repo a analizar |
| `--github-token` | No | str | Token opcional para repos privados |
| `--model` | No | str | Modelo Ollama (default: qwen3.5:9b) |

### Salida esperada

1. **Durante el proceso:** Mensajes de progreso con rich.progress
2. **Después de 1 repositorio:** Prompt interactivo para asignar nombres
3. **Al finalizar:** Mensaje de confirmación y ubicación del PDF generado

---

## 3. Tests de Aceptación (Failing First)

### Test Suite: `tests/test_contrib_analysis.py`

#### Test 1: Comportamiento sin repositorio (failing initial)

```python
# tests/test_contrib_analysis.py::test_sanity_check_initial
def test_sanity_check():
    """Verifica que la aplicación inicia correctamente sin repositorios"""
    import sys
    from typer.testing import CliRunner
    from contrib_analysis.app import app
    
    runner = CliRunner()
    
    # Debe fallar indicando falta de --url (antes de la implementación)
    result = runner.invoke(app, [])
    
    assert "Usage: contrib analysis --url URL" in result.output
    # Este test falla al inicio hasta implementar el parser CLI
```

#### Test 2: Extracción de commits sin LLM (failing)

```python
def test_extract_commits_without_llm():
    """Verifica que se extraen commits correctamente sin depender de Ollama"""
    import os
    from unittest.mock import patch, MagicMock
    
    # Crear repositorio temporal con commits falsos
    repo = tempfile.mkdtemp()
    subprocess.run(["git", "init"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "test@test.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=repo, check=True)
    
    # Simular 2 commits con diferentes autores
    with patch("subprocess.run") as mock_run:
        # Configurar mocks para git log y diff-tree
        mock_run.side_effect = [
            subprocess.CompletedProcess(["git", ...], 0, b"sha1\nsha2"),  # git log
            b"",  # git diff-tree vacío
            None  # API de GitHub mock
        ]
        
        # Esta llamada debe fallar porque la implementación no existe
        from contrib_analysis.git_parser import GitParser
        parser = GitParser(repo_url="file://" + repo, github_token=None)
        commits = parser.extract()  # Falla aquí hasta implementar
        
    assert False, "Debería haber implementado extract_commits"
```

#### Test 3: Cálculo determinista de porcentajes (failing)

```python
def test_deterministic_percentage_calculation():
    """Verifica que los porcentajes se calculan correctamente en Python puro"""
    
    total_lines = 1000
    john_lines = 450
    maría_lines = 300
    
    # Cálculo manual esperado
    expected_john = (john_lines / total_lines) * 100  # 45.0%
    expected_maría = (maría_lines / total_lines) * 100  # 30.0%
    
    from contrib_analysis.calculator import calculate_percentages
    
    result = calculate_percentages(
        total=total_lines,
        john=john_lines,
        maría=maría_lines
    )
    
    assert abs(result["john"]["percentage"] - expected_john) < 0.01
```

#### Test 4: Clasificación por categorías (failing)

```python
def test_categorization_deterministic():
    """Verifica que la clasificación de archivos es determinista"""
    
    archivo_frente = {
        "ruta": "src/components/Button.tsx",
        "líneas": 50
    }
    
    archivo_backend = {
        "ruta": "src/api/routes.py",
        "líneas": 30
    }
    
    from contrib_analysis.classifier import classify_file
    
    resultado_frente = classify_file(archivo_frente)
    assert resultado_frente == "frontend"
    
    resultado_backend = classify_file(archivo_backend)
    assert resultado_backend == "backend"
```

---

## 4. Restricciones y Gotchas

### 4.1 Reglas de IA local (Ollama)

- **Prohibido** cualquier API de IA en la nube
- Todas las llamadas a Ollama: `http://localhost:11434/api/generate`
- Modelo configurable por CLI (`--model qwen3.5:9b`)
- El LLM **nunca** calcula porcentajes (solo texto narrativo)

### 4.2 Cálculos en Python puro

- Todos los porcentajes usan `int/float` de Python 3.12+
- Redondeo a 2 decimales: `round(porcentaje * 100, 2) / 100`
- Determinismo garantizado (sin random ni fechas en cálculos)

### 4.3 Windows gotchas verificados

- `uv` no está en PATH → usar `python -m uv run --project . <cmd>`
- Rutas con espacios → `subprocess` con lista de argumentos, nunca `shell=True`
- `core.autocrlf=true` en repositorios Git locales → normalizar a LF si necesario

### 4.4 fpdf2 para PDFs UTF-8

- Codificación siempre UTF-8
- Soporte correcto para caracteres especiales (ñ, tildes)
- Tamaño máximo de página: A4 estándar

---

## 5. Estructura de Archivos del Proyecto

```
repo-contrib-pdf/
├── .sdd/
│   ├── prd.md                  ← Este documento maestro
│   └── specs/                  ← Specs para issues individuales (en próximo paso)
├── contrib_analysis/
│   ├── __init__.py
│   ├── cli.py                  # Entrypoint con typer
│   ├── git_parser.py           # Extracción de commits y diffs
│   ├── github_api.py           # Llamadas a GitHub API con rate-limit
│   ├── classifier.py           # Clasificación por categorías
│   ├── calculator.py           # Cálculos deterministas de porcentajes
│   ├── pdf_generator.py        # Generación con fpdf2
│   └── llm_analyzer.py         # Invocación a Ollama para texto narrativo
├── tests/
│   ├── __init__.py
│   └── test_contrib_analysis.py
├── cache/                      # Repositorios clonados
└── reports/                    # PDFs generados
```

---

## 6. Cronograma de Implementación (TDD)

### Fase 1: CLI básico y parsing de args (Tests failing → implementación mínima)
- [x] Test `test_sanity_check` failing
- [ ] Implementar `cli.py` con typer
- [ ] Implementar parseo de `--url`, `--github-token`, `--model`

### Fase 2: Extracción de datos Git
- [ ] Implementar `git_parser.py`
- [ ] Test `test_extract_commits_without_llm` failing → passing

### Fase 3: API de GitHub y detección de bots
- [ ] Implementar `github_api.py` con manejo de rate-limits
- [ ] Patrones de detección de bots/IA en nombres, emails, trailers

### Fase 4: Cálculos deterministas
- [ ] Implementar `calculator.py` con algoritmo de porcentajes
- [ ] Implementar `classifier.py` con mapeo de categorías

### Fase 5: Interacción y generación final
- [ ] Implementar prompts interactivos con rich
- [ ] Implementar `llm_analyzer.py` para análisis cualitativo
- [ ] Implementar `pdf_generator.py` con fpdf2

### Calidad final:
```bash
python -m uv sync && ruff check . && pytest
```

---

## 7. Definiciones del Dicionario Técnico

| Término | Definición en este contexto |
|---------|----------------------------|
| `contribuidor humano` | Autor con nombre/email no coincidente con patrones de bot/IA |
| `contribuidor IA/bot` | Autor con patrones: cloude, copilot, dependabot, github-actions, etc. |
| `categoría técnica` | Una de las 5 categorías definidas (frontend, backend, conexiones_api_servidores, limpieza_datos, ml_ia_automatizaciones) |
| `nombre asignado` | Nombre humano dado por el usuario a cada contribuidor (ej: "Juan Pérez") en lugar del username crudo |
| `normalización al 100%` | En Sección 2, los porcentajes por categoría se normalizan entre los humanos para que sumen ~100% por categoría |

---

**Documento aprobado:** Thu Dec 17 2026 (fecha del entorno)  
**Estado:** Especificación SDD aprobada, lista para implementación TDD  