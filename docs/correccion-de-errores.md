# Corrección de errores

Cuando el servidor rechaza algo, la app explica en español qué pasó, señala la causa en el XML o en las filas y deja lista una corrección. **Nada se envía sin confirmación.**

Diseño: `docs/superpowers/specs/2026-12-16-correccion-de-errores-design.md`.

## Dónde aparece

| Lugar | Qué hace |
|---|---|
| **Auditoría › error › «Ver detalle y corregir…»** | Sección «Cómo corregirlo»: título y explicación del código, hallazgos en el XML guardado y botones. Cada corrección abre «Revisar la corrección» (resumen, XML corregido y original); solo «Reenviar corregido» lo envía, al mismo servidor y con la misma cuenta, y el reenvío queda en Auditoría. |
| **Transmisión › barra de rechazo › «Cómo corregirlo…»** | Diagnostica el lote rechazado de la cola, lo corrige en disco y reintenta. Si faltan curvas en el log, las agrega (UpdateInStore de `logCurveInfo`). |
| **Transmisión › Destinos › «Cuarentena (N)»** | Lotes apartados: diagnóstico, corrección, «Reintegrar a la cola» (sale antes que lo más nuevo) o «Descartar lote…». Todo queda en Auditoría. |

## Qué detecta y qué corrige

| Código | Hallazgo | Corrección |
|---|---|---|
| −1056 | Saltos de orden (el primero, con sus índices) | Ordenar las filas, sin índices repetidos (gana la última) |
| −1051 | Filas con más o menos valores que curvas | Quitar esas filas |
| −443 y otros | Unidades fuera del diccionario WITSML, con la más parecida | Usar las unidades sugeridas |
| −452 | `unitList` distinta de las curvas, leída del `logCurveInfo` del XML o del propio mensaje del DataStore («… no coincide con logCurveInfo ('min/m')») | Rearmar `unitList` |
| −1058 | Intervalos con tope mayor que la base | Invertir tope y base |
| −405 en alta / −433 en actualización | El objeto ya existe / no existe | Enviar como actualización / como alta (si el XML trae la cabecera) |
| −481 | Falta el pozo o el wellbore | Crear el que falta (con confirmación) y reenviar |
| −456 / −1006 | Lote demasiado grande | Partir en lotes dentro de los límites |
| −440 / −441 / −411 | `OptionsIn` no aceptado | Reenviar sin `OptionsIn` |
| 401/403 | Contraseña rechazada | Abrir «Contraseña…» del servidor |
| 429/503, red | Servidor ocupado o sin respuesta | Explica qué esperar; el XML queda guardado |

- **Otros problemas del mismo XML.** Se reportan aunque el código sea otro, por ejemplo una unidad inválida en un −1056 o filas desordenadas en un −452. Si hay más de una corrección encadenable, aparece **«Corregir todo»**: aplica todas en orden, para no recibir un segundo rechazo.
- **Códigos sin corrección automática.** Se muestra el texto oficial traducido y qué revisar. Los textos salen de `WMLS_GetBaseMsg` del DataStore (`docs/referencia/getbasemsg-datastore-2026-12-15.json`).

## Hallazgo para el equipo del DataStore

`WMLS_GetBaseMsg` responde «Unknown error code» para −425, −440, −441, −442 y −452, aunque el servidor sí los usa. La spec (§240) dice que debe cubrir todos los códigos que el servidor emite.

## Verificado en vivo

`tests/integration/test_live_fixes.py` (16-dic-2026), contra el DataStore:

1. Se creó un log al momento desde el catálogo y el servidor apareció «En línea» con su latencia.
2. Se envió un lote con la unidad equivocada y las filas desordenadas. El servidor respondió −452 y el error quedó en Auditoría con su XML.
3. El diagnóstico encontró los dos problemas y «Corregir todo» los resolvió en un solo reenvío. El servidor lo aceptó y el log quedó con las filas 10, 11 y 12 en orden; el reenvío también quedó en Auditoría.
