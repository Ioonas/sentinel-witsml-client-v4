# Auditoría visual · plan de implementación

> Spec aprobado: docs/superpowers/specs/2026-12-29-auditoria-visual-design.md
> Cada tarea: prueba que falla → cambio mínimo → prueba en verde. Suite completa al final.

**Goal:** corregir los 12 hallazgos visuales del relevamiento, sin rediseñar.

**Tareas (en orden)**

1. **Tema: combos y doble spin** (hallazgos 2 y 9). Regla `QComboBox::drop-down` sin borde propio; `QDoubleSpinBox` con el
   mismo estilo que `QSpinBox`. Prueba: la hoja de estilo define ambas reglas; el campo de dogleg mide lo mismo que un QLineEdit.
2. **Listas de fuentes** (hallazgo 1). Helper `style_source_list(list)` en `ui/styles/lists.py`: separación de 4 px entre
   elementos y sangría del sub-renglón. Aplicado en Fuentes WITS0 y en Transmisión. Prueba: `visualItemRect` deja hueco entre
   elementos consecutivos.
3. **Alineación de encabezados** (hallazgos 7 y 8). Helper `align_headers(table, right_columns)` en `ui/tables.py`; Mapeo
   (Offset a la derecha; Descripción a la izquierda) y tabla de servidores de Configuración. Prueba: el encabezado de cada
   columna numérica tiene alineación derecha.
4. **Textos cortados** (hallazgos 3 y 11). Placeholders que caben en el ancho del campo a 1280×720. Prueba: el ancho del
   texto del placeholder cabe en el campo (fontMetrics).
5. **Etiquetas de diálogo** (hallazgo 10). `horizontalSpacing` mínimo de 8 px en los formularios del diálogo de destino.
   Prueba: `QFormLayout.horizontalSpacing() >= 8`.
6. **Guía de inicio** (hallazgo 12). Columna izquierda dentro de un área con desplazamiento; sangría de pasos. Prueba: el
   último párrafo queda dentro de la zona desplazable.
7. **Botones solo de ícono** (hallazgo 5 y 6). Tooltip visible en cada botón sin texto; cuadrícula de Mapeo en filas de igual
   ancho. Prueba: cada QToolButton sin texto tiene tooltip; los botones de una fila miden lo mismo.
8. **Estados vacíos del Servidor** (hallazgo 4). Mismo margen superior en los dos recuadros. Prueba: ambos quedan a la misma
   altura en `geometry().top()`.

**Verificación final:** capturas antes/después con `/tmp/auditoria_visual/capturar.py` y `dialogos.py`; suite completa en verde.
