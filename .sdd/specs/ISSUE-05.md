# ISSUE-05: Generador de PDF con Análisis Cualitativo vía IA Local

## Resumen
Implementar el módulo que redacta la narrativa cualitativa usando Ollama local (model configurable) y genera el informe final en PDF con `fpdf2`. Este es el único punto donde entra IA: para la generación textual descriptiva, nunca para cálculos de porcentajes.

## Objetivo
Crear funciones para:
- Extraer datos normalizados de ISSUE-04 (mapa de nombres asignados)
- Generar descripción narrativa per autor con Ollama usando solo el nombre real
- Construir PDF UTF-8 con `fpdf2`: título, subtítulo, tablas de categorías y narrativa por autor

## Entradas
- `NormalizedAuthorMap` de ISSUE-04
- Listas totales de eventos clasificados (ISSUE-03)
- Configuración Ollama: modelo default `qwen3.5:9b`, timeout 120s
- Ruta para caché de prompts (opcional, para evitar llamadas duplicadas)

## Salidas
- PDF con:
  - **Título**: `Análisis contribución de trabajo (<nombre del grupo>)`
  - **Subtítulo**: `(<lista ordenada alfabética de nombres asignados>)`
  - Sección resumen estadístico (porcentajes totales)
  - Tabla por categoría con top 3 autores
  - Sección narrativa per autor (texto generado por IA local)

## Contratos Pydantic v2 (ISSUE-05/pdf.py)

```python
class PDFConfig(BaseModel):
    group_name: str
    model_name: str = "qwen3.5:9b"
    timeout: int = 120

class AuthorNarrative(BaseModel):
    name: str
    summary_text: Optional[str] = None  # IA generada o None si falla
    fallback: str = "Contribuyó en commits, PRs y/o eventos push durante el periodo analizado."

class PDFContent(BaseModel):
    title: str
    subtitle: str
    stats_table: DataFrame  # porcentajes totales
    category_tables: Dict[str, DataFrame]  # top 3 por categoría
    narratives: Dict[str, AuthorNarrative]  # IA generada o fallback

def generate_pdf_data(
    author_map: NormalizedAuthorMap,
    contribution_stats: ContributionStats,
    config: PDFConfig,
) -> PDFContent:
    """Construye el contenido del PDF antes de generar las páginas"""
    ...

async def render_pdf_content(
    pdf_config: PDFConfig,
    data: PDFContent,
    output_path: str,
) -> None:
    """Escribe el archivo PDF UTF-8 usando fpdf2"""
    ...
```

## Prompt para Ollama (narrativa per autor)

Plantilla fija que asegura consistencia en todos los runs:

```system_prompt
Eres un redactor técnico neutral. Describe las contribuciones de {name} basándote ÚNICAMENTE en estos datos objetivos:

- Archivos tocados: {files_list}
- Categorías donde trabajó: {categories_list}
- Porcentaje total de su esfuerzo: {percent}% del proyecto

Reglas estrictas:
1. NUNCA inventes detalles no presentes en los datos.
2. Usa SOLO el nombre asignado '{name}', nunca username/email.
3. Si la categoría es 'conexiones_api_servidores', menciona integración con APIs o bases de datos.
4. Limita a 3-5 oraciones técnicas concisas.

Escribe en español neutro sin adjetivos subjetivos ('impressive', etc.).

Respuesta esperada:
"{name} trabajó principalmente en [{categories_list}]. Su esfuerzo representó {percent}% del total, enfocándose en [files_list]. Destaca por su contribución consistente en commits y PRs durante el periodo analizado."
```

## Implementación en 3 módulos atómicos

### pdf.py (ISSUE-05/1)
- Clase `PDFBuilder` que extiende `fpdf2.FPdf`
- Métodos: `add_title`, `add_table`, `add_narrative_block`
- Soporte UTF-8 para acentos hispanos sin dependencias extra

### llm.py (ISSUE-05/2)
- Función `generate_narrative(name, data, config)` que llama Ollama
- Manejo de rate-limit con reintentos exponenciales (max 3 intentos)
- Fallback a texto predefinido si Ollama falla o el modelo no carga

### main.py (ISSUE-05/3) - finalización del entrypoint
- Orquesta la secuencia: ISSUE-02 → ISSUE-04 → ISSUE-03 → ISSUE-05
- `python -m uv run --project .` con flags: `--url <repos> --group-name <nombre>`
- Salida PDF guardada en ruta relativa (ej: `./output/report.pdf`)

## Sección Metodológica

### Atribución Humano vs Bot/Ia (100% determinista en Python)

El sistema clasifica cada autor como **humano** o **automatizado** con reglas estrictas:

1. **Lista de autores bots excluidos** (cargada desde `config.yml` o hardcodeado):
   - `dependabot[bot]`, `github-actions[bot]`, `pre-commit-ci[bot]`, `Renovate Bot`, etc.
   - Patrones globales: `@web-flow`, `twitter-bot`, `sentry[bot]`

2. **Criterio de exclusión**: Si el nombre del autor contiene alguna de las strings exactas o patrones, se excluye antes de cualquier cálculo.

3. **Fórmula de atribución 70/30 (para casos ambigüosos)**:
   - Si un autor aparece con alias tanto humanos como bots después de la normalización (caso raro), se aplica:
     - **70%**: atribuir a todos los aliases humanos identificados.
     - **30%**: distribuir entre los aliases bots/automatizados restantes.
   - Esto asegura que el humano sea reconocido como contribuidor principal.

### Sanitizador post-LLM (ISSUE-05/pdf.py)

Para garantizar calidad del texto generado, se aplica un paso de limpieza después de recibir la respuesta de Ollama:

```python
def sanitize_narrative(text: str, author_name: str) -> str:
    """
    Elimina artefactos no deseados de la respuesta LLM:
    - Prefix/suffix conversacional: "Sure!", "Aquí está:", etc.
    - Metadatos del modelo: "model: qwen3.5", timestamps, token counts.
    - Traducciones accidentales a inglés u otras lenguas.
    
    Reglas de limpieza:
    1. Quitar todo antes y después de la primera oración coherente en español.
    2. Extraer solo el primer bloque que coincida con el patrón de narrativa esperada.
    3. Asegurar que el nombre {author_name} aparezca exactamente una vez al inicio.
    
    Retorna texto limpio o fallback si no hay coincidencia válida.
    """
    ...
```

### Flag `--hide-bots` en la CLI

La interfaz de línea de comandos permite opcionalmente omitir bots por completo:

- **Default**: mostrar todos los autores humanos, excluyendo bots automáticamente.
- **Flag `--hide-bots`**: si se pasa, el PDF incluye solo contribuciones humanas y omite totalmente cualquier autor con comportamiento automatizado detectado (aunque ya estén excluidos en cálculos).
- **Uso**: útil para informes ejecutivos que no deben mencionar nombres de bots en absoluto.

### Formato exacto del título/subtítulo del PDF

El PDF debe seguir este formato estricto:

```text
Título: Análisis contribución de trabajo (<nombre del grupo>)
Subtítulo: (<lista ordenada alfabética de nombres asignados humanos>, separados por ", ")
Ejemplo: "Análisis contribución de trabajo (Equipo Alpha)
         (Ana López, Carlos Ruiz, María García)"
```

Los nombres asignados **nunca** incluyen los bots; se usan los aliases normalizados del usuario.

### Contratos Pydantic v2 (ISSUE-05/pdf.py) actualizados

```python
class PDFConfig(BaseModel):
    group_name: str
    model_name: str = "qwen3.5:9b"
    timeout: int = 120
    hide_bots: bool = False  # Flag para excluir visualmente bots del PDF final

class AuthorNarrative(BaseModel):
    name: str  # Nombre asignado (humano)
    summary_text: Optional[str] = None  # IA generada o None si falla
    fallback: str = "Contribuyó en commits, PRs y/o eventos push durante el periodo analizado."

class BotFilter(BaseModel):
    pattern: str  # Patrón regex o literal para detectar bots
    is_bot: bool = True

class PDFContent(BaseModel):
    title: str  # Formato fijo con grupo
    subtitle: str  # Lista alfabética de nombres asignados humanos solo
    stats_table: DataFrame  # porcentajes totales (solo humanos)
    category_tables: Dict[str, DataFrame]  # top 3 por categoría (solo humanos)
    narratives: Dict[str, AuthorNarrative]  # IA generada o fallback
    sanitized_texts: Dict[str, str]  # Texto post-sanitizado per autor
```

### Consideraciones de calidad

#### Determinismo del prompt
- Usar el mismo prompt exacto cada vez para garantizar consistencia con Ollama
- Si Ollama devuelve variaciones, elegir la primera respuesta válida por orden cronológico

#### Robustez a fallos del modelo
- Timeout hard de 120s por llamada Ollama
- Mensaje claro en logs si se usa fallback (no afecta el PDF visualmente)
- Permitir pasar `--model none` para saltar la generación IA y usar solo fallback

## Testing con respx

```python
@pytest.mark.asyncio
async def test_ollama_narrative_generation():
    with respx.mock:
        respx.post("http://localhost:11434/api/generate")\
            .respond(
                status_code=200,
                json={
                    "response": "Juan Pérez trabajó principalmente en [backend, frontend]...",
                    "done": True,
                }
            )
        result = await generate_narrative("Juan Pérez", mock_data, config)
        assert "backend" in result.summary_text.lower()

@pytest.mark.asyncio
async def test_sanitize_narrative_removes_prefix():
    raw = "¡Hola! Juan Pérez trabajó en backend.\n\nmodel: qwen3.5\nDone."
    cleaned = sanitize_narrative(raw, "Juan Pérez")
    assert cleaned.startswith("Juan Pérez trabajó")
    assert "model:" not in cleaned
```

## Flujo completo de la CLI (secuencia de todos los specs)

1. **Entrada**: `python -m uv run --project . --url <repos> --group-name <nombre>`
2. **ISSUE-01/ISSUE-02**: Extraer eventos y validar contra bots (Pydantic contracts)
3. **ISSUE-04**: Fusionar alias → prompt interactivo para nombres reales
4. **ISSUE-03**: Clasificar eventos y calcular porcentajes deterministas
5. **ISSUE-05**: Generar narrativa con IA local, sanitizar texto y PDF final

### Determinismo del prompt
- Usar el mismo prompt exacto cada vez para garantizar consistencia con Ollama
- Si Ollama devuelve variaciones, elegir la primera respuesta válida por orden cronológico

### Robustez a fallos del modelo
- Timeout hard de 120s por llamada Ollama
- Mensaje claro en logs si se usa fallback (no afecta el PDF visualmente)
- Permitir pasar `--model none` para saltar la generación IA y usar solo fallback

## Testing con respx

```python
@pytest.mark.asyncio
async def test_ollama_narrative_generation():
    with respx.mock:
        respx.post("http://localhost:11434/api/generate")\
            .respond(
                status_code=200,
                json={
                    "response": "Juan Pérez trabajó principalmente en [backend, frontend]...",
                    "done": True,
                }
            )
        result = await generate_narrative("Juan Pérez", mock_data, config)
        assert "backend" in result.summary_text.lower()
```

## Flujo completo de la CLI (secuencia de todos los specs)

1. **Entrada**: `python -m uv run --project . --url <repos> --group-name <nombre>`
2. **ISSUE-01/ISSUE-02**: Extraer eventos y validar contra bots (Pydantic contracts)
3. **ISSUE-04**: Fusionar alias → prompt interactivo para nombres reales
4. **ISSUE-03**: Clasificar eventos y calcular porcentajes deterministas
5. **ISSUE-05**: Generar narrativa con IA local y PDF final
