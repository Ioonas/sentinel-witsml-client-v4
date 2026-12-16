# Proyecto 3 · Módulo de corrección de errores — diseño

**Estado:** Aprobado (enfoque B, 15-dic-2026; «continúa con el módulo de corrección de errores», 16-dic-2026)

## Intención

Cuando el servidor rechaza algo, la app explica en español qué pasó, señala en el XML o en las filas la causa exacta y deja lista una corrección. El operador la revisa y decide; **nada se envía sin su confirmación**.

## Fuentes

- Mensajes oficiales del DataStore (`WMLS_GetBaseMsg`, 15-dic-2026), copiados en `docs/referencia/getbasemsg-datastore-2026-12-15.json`.
- Reglas propias del servidor (`docs/datos-de-creacion.md`): −452, −1056, −1057, −1058 y −1059.
- Diccionario de unidades WITSML que ya trae la app (`witsml_units.json`) y alias del cliente anterior (`legacy_unit`).
- Límites del servidor: GetCap, −456 y −1006.

## Dónde aparece

1. **Auditoría › Detalle de un error:** sección «Cómo corregirlo», con:
   - qué pasó;
   - qué encontró la app en el XML guardado;
   - botones de corrección. Cada uno abre una vista previa (antes/después y resumen) con «Reenviar corregido», que envía al mismo servidor con la misma cuenta y queda auditado.
2. **Transmisión › barra de rechazo:** «Cómo corregirlo…» diagnostica el lote rechazado de la cola y aplica la corrección sobre las filas en disco. Luego reintenta, sin pasar por cuarentena.
3. **Transmisión › Cuarentena (N):** lista de lotes apartados, con diagnóstico y corrección de cada uno. Cada lote se puede «Reintegrar a la cola» corregido o «Descartar».

## Diagnósticos y correcciones

| Código | Qué encuentra | Corrección preparada |
|---|---|---|
| −1056 | Primera fila fuera de orden y cuántas hay | Ordenar las filas por índice (sin duplicados, gana la última) |
| −1051 | Filas con más o menos valores que curvas | Quitar esas filas (se listan) |
| −443 / unidades | Unidades que no están en el diccionario, con la sugerencia más cercana | Reemplazar por la unidad sugerida |
| −452 | `unitList` que no coincide con `logCurveInfo` del mismo XML | Rearmar `unitList` desde las curvas |
| −1058 | Intervalos con tope mayor que la base | Invertir tope y base de esos intervalos |
| −405 (alta) | El objeto ya existe | Enviar como actualización |
| −433 (actualización) | El objeto no existe | Enviar como alta (si el XML trae la cabecera) |
| −481 | Falta el pozo o el wellbore padre | Crear el padre que falta (con confirmación) y reenviar |
| −456 / −1006 | Lote más grande que el permitido | Partir en lotes dentro de los límites |
| −440 / −441 / −411 | Opciones de `OptionsIn` que el servidor no acepta | Reenviar sin esas opciones |
| Log sin curvas del perfil | Curvas del perfil que faltan en el log (error previo al envío) | Agregar las curvas al log (`UpdateInStore` de `logCurveInfo`) y reintentar |
| 401/403, 429/503, red | — | Contraseña…, esperar o revisar la conexión, según el caso |

Los demás códigos muestran el texto oficial traducido y qué revisar.

## Fuera de alcance

- Corregir automáticamente sin confirmación.
- Validar contra el XSD en la app: los esquemas no vienen con el instalador.
- Borrar hijos en cascada ante −432: solo se explica qué hijos hay que borrar antes.

## Decisiones del diseñador (revisables)

- La vista previa muestra el XML corregido completo y un resumen de cambios, no un diff línea por línea.
- En la cola se corrige el lote rechazado en disco y se reintenta; la cuarentena es para lo que el operador ya apartó.
- Cada reenvío corregido queda en Auditoría como una operación más.
