# Cifras alineadas en Auditoría y Mapeo: diseño (lote 5)

**Estado:** Pendiente de aprobación (2026-12-28).

## Intención
Las cifras de las tablas deben leerse de un vistazo: alineadas a la derecha y con ancho fijo, como ya ocurre en Transmisión. Hoy, en Auditoría y Mapeo, esas cifras van alineadas a la izquierda y con la fuente de texto normal, así que las columnas no se comparan bien al recorrerlas.

## Alcance
- **Auditoría:** columna «Duración (ms)».
- **Mapeo de canales:** columna «Offset».
- No cambia: fechas, textos, códigos ni los diálogos.

## Enfoque
Se reutiliza `ui/tables.numeric_item`, la misma función que usa Transmisión. Ninguna regla nueva.

Alternativa descartada: crear un estilo de celda propio por vista. Duplicaría la regla y podría divergir de Transmisión.

## Riesgo a medir
Auditoría carga hasta 5000 filas. `numeric_item` crea una fuente por celda, así que la carga puede subir. Línea base actual: 275 ms para cargar, 65–150 ms para filtrar. Se mide antes y después; si la carga sube más de 10 %, la fuente se comparte en lugar de crearse por celda.

## Pruebas
- Las celdas numéricas quedan alineadas a la derecha y con familia monoespaciada.
- Las celdas de texto no cambian.
- Render 1280×720 en oscuro y claro de Auditoría y Mapeo.
- Medición de carga de Auditoría antes y después.

## Fuera de alcance
- Elidir «Ubicación» con letra grande (P-05 Q2): depende de Windows.
- Migrar tablas a modelo (P-07 Q1).
- Ajustes de BIGFONT (retirados).
