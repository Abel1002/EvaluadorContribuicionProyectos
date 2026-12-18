# ADR-005: Gráficos donut vectoriales con fpdf2 y colores deterministas por contribuidor

**Estado:** Accepted
**Issue:** ISSUE-07

## Contexto

El informe PDF necesita gráficos de contribución por persona en la Sección 1 y en cada
categoría técnica de la Sección 2, con la misma identidad visual por alumno. Las
opciones habituales (matplotlib) añaden dependencias nativas pesadas y producen
imágenes raster. Además, la asignación de colores no puede depender del orden de
ejecución ni de datos externos.

## Decisión

1. **Gráficos con primitivas vectoriales de `fpdf2`** (`polygon` y `circle`). Sin
   `matplotlib` ni imágenes intermedias. El donut se compone de sectores poligonales
   de paso ≤ 3° y un círculo blanco interior.
2. **Paleta fija** de 10 colores RGB para humanos y grises neutros para bots/IA, en
   `src/repo_contrib/colors.py`. Más de 10 humanos se resuelven con colores generados
   de forma determinista (tono con ángulo áureo).
3. **Orden estable por nombre asignado** para repartir colores. El mismo conjunto de
   nombres produce siempre los mismos colores. El color no se persiste entre informes.
4. **Bloques con control de salto de página** (`will_page_break`) para que donut y
   leyenda nunca se corten.

## Consecuencias

- Sin dependencias nuevas: solo se usa `fpdf2`, ya existente.
- Los gráficos son nítidos a cualquier zoom y se imprimen bien en blanco y negro
  (la leyenda siempre lleva el nombre y el porcentaje).
- Un alumno puede cambiar de color entre informes con grupos distintos. Es un límite
  aceptado: la consistencia exigida es dentro de un mismo PDF.
- Los porcentajes siguen calculándose solo en Python (`percentage_engine.py`). El
  donut solo visualiza valores ya calculados.
