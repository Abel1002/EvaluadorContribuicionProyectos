# ISSUE-04: Módulo de Atribución y Normalización de Nombres

## Resumen
Implementar el servicio que mapea usernames/emails crudos de GitHub a nombres reales asignados por el usuario, fusionando alias automáticamente. Este módulo es independiente del cálculo numérico y prepara los datos para la generación narrativa cualitativa.

## Objetivo
Crear clases y funciones para:
- Almacenar pares `username` → `nombre_real` en un diccionario normalizado
- Detectar coincidencias de email (`@github.com`) con usernames existentes
- Unir múltiples aliases del mismo nombre bajo una única entrada canónica
- Validar que los nombres asignados no estén vacíos antes de la generación PDF

## Entradas
- Lista de `GitEvent` con metadatos de autor (`author_name`, `author_email`, `login`)
- Respuesta interactiva del CLI (lista de `name=value` o modo `batch`)

## Salidas
- Diccionario `AuthorMap` con claves como nombres canónicos y valores como listas de alias fusionados
- Lista plana de `(nombre_real, lista_de_alias)` para la salida del informe final

## Reglas deterministas de fusión de alias

1. **Canonicidad por nombre real**: dos entradas se fusionan si el `nombre_real` es idéntico (ignorando tildes y mayúsculas según normas hispanas).
2. **Preservación de orden**: el primer alias encontrado por GitHub aparece primero en la lista; los adicionales se añeden al final.
3. **Nulo vacio**: si el usuario no asigna ningún nombre real (ej: `""`), todos los aliases se mantienen separados pero marcados como "no renombrado".
4. **Validación de entrada**: ningún alias puede contener control de caracteres ASCII < 32 o guiones largos (más de 50 chars consecutivos).

## Algoritmo de atribución paso a paso

### Fase A: Construcción del diccionario crudo
```python
author_map = {}  # {nombre_real_canonico: {aliases: [], email: None, login: None}}

for event in filtered_events:
    raw_name = event.author_name or event.login
    raw_email = event.author_email
    slug = normalize(raw_name)  # sin tildes, minúscula
    
    if slug not in author_map:
        author_map[slug] = {
            "canonical": raw_name,  # primer nombre encontrado (original)
            "aliases": [raw_name],
            "emails": {},           # {email: login}
        }
    
    email_key = raw_email.split("@")[1] if "@" in raw_email else None
    if email_key:
        author_map[slug]["emails"][email_key] = raw_name
    
    existing_aliases = author_map[slug]["aliases"]
    if raw_name not in existing_aliases:
        existing_aliases.append(raw_name)
```

### Fase B: Prompt interactivo para asignación de nombres reales
- Mostrar tabla con `(alias, email)` y pedir `nombre_real` (por ejemplo: `Juan Pérez`).
- Si el usuario responde un nombre existente, fusionar inmediatamente.
- Soporte para `batch` que lee todas las líneas en una sola respuesta.

### Fase C: Generación de diccionario final normalizado
```python
final_map = {
    nombre_real: {
        "aliases": lista_fusionada,
        "emails": dict_emails,
        "first_seen": primer_login_encuentrado,
    }
    for nombre_real, entrada in author_map.items()
}
```

## Contratos Pydantic v2 (ISSUE-04/contracts.py)

```python
@dataclass
class AuthorAlias:
    login: str
    email: Optional[str] = None
    canonical_name: str  # nombre real original del primer encuentro

class AuthorMapItem(AuthorAlias):
    aliases: List[AuthorAlias]
    emails: Dict[str, str]

class NormalizedAuthorMap(BaseModel):
    """Diccionario plano de nombre_real → data"""
    authors: Dict[str, AuthorMapItem] = Field(default_factory=dict)
    
class AuthorResponse(BaseModel):
    """Resultado normalizado para la fase C del prompt"""
    name: str  # nombre canónico elegido por el usuario
    aliases: List[str]
    emails: Dict[str, str]
    canonical_login: str
```

## Consideraciones de calidad

- **Determinismo**: el orden de iteración de diccionarios en Python 3.7+ garantiza consistencia entre runs idénticos.
- **Validación de alias**: usar `re.match` con `[^\x00-\x1f\x7f-]` para excluir control ASCII no imprimible.
- **Unicode normalization**: aplicar `unicodedata.normalize('NFKD')` antes de comparar nombres hispanos (ignora tildes para fusión).

## Testing (pytest)

```python
def test_alias_fusion_same_name():
    events = [
        GitEvent(login="alice-bot", name="Alice B.", email="alice@example.com"),
        GitEvent(login="alice-v2", name="Alice B.", email=None),
    ]
    result = build_author_map(events)
    assert "Alice B." in result.authors
    assert len(result["Alice B.".aliases]) == 2

def test_different_names_not_fused():
    events = [
        GitEvent(login="alice", name="Alice A."),
        GitEvent(login="bob", name="Bob"),
    ]
    result = build_author_map(events)
    assert "Alice A." in result.authors
    assert "Bob" in result.authors
```

## Flujo de integración en la CLI

1. ISSUE-02 extrae todos los eventos con metadatos crudos.
2. ISSUE-04 construye el diccionario de alias y lanza el prompt interactivo (typer `prompt`).
3. El usuario fusiona o mantiene separados los autores.
4. ISSUE-05 usa el mapa final para generar la narrativa del PDF.
