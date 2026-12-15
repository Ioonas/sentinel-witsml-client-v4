# Fase 5 · Detalle SOAP en Auditoría — diseño corto

**Estado:** En revisión

## Intención

Poder abrir cualquier operación de Auditoría para entender qué pasó. En un rechazo se ve el XML enviado y la respuesta exacta. En un envío correcto se ven los datos que identifican qué se mandó. El ID de correlación permite encontrar la misma operación en la auditoría del DataStore.

## Decisión del usuario (15-dic-2026)

- **Errores:** se guarda el XML completo enviado (`XMLin` y `OptionsIn`) y la respuesta completa del servidor. Cuenta como error todo resultado sin código positivo, incluidos los rechazos WMLS, los SOAP Fault, el HTTP 4xx/5xx y la falta de respuesta por red o timeout.
- **Correctas:** no se guarda el XML. Solo se guardan los datos necesarios para identificar la operación (ver abajo).

## Enfoques considerados

| Enfoque | Ventaja | Costo | Elegido |
|---|---|---|---|
| A. XML de todo, con tope de 50 MB | Se ve cualquier envío | Mucho volumen por WITS0; guarda valores de curvas | No |
| B. XML solo de errores; resumen ampliado de las correctas | Poco volumen; evidencia donde importa | Un envío correcto no se puede reproducir byte a byte | **Sí** |
| C. Elegible en Configuración | Flexible | Más superficie y una opción que casi nadie cambia | No |

## Datos que se guardan siempre (también en las correctas)

Se suman a lo que ya registra la entrada de auditoría (hora, operación, objeto, UID, pozo y wellbore, código, mensaje, detalle, ms y servidor):

- **`correlation_id`:** la cabecera `x-correlation-id` de la respuesta. Va vacío si no hubo respuesta.
- **`http_status`:** el código HTTP de la respuesta. Va 0 si no hubo respuesta.
- **`options_in`:** el texto tal cual se envió.
- **`bytes_out` / `bytes_in`:** tamaño del sobre enviado y de la respuesta sin comprimir.
- **`name`:** nombre del objeto, si viene en el XML.
- **`index_range`:** rango que cubre el envío, en la unidad del XML:
  - en un log, el primer y el último índice de las filas `<data>`;
  - en una trayectoria, la primera y la última md;
  - en un mudLog, el primer `mdTop` y el último `mdBottom`.
- **`curves`:** mnemónicos de las curvas enviadas (log), en el orden de `mnemonicList`.

No se guardan valores de curvas, cabeceras HTTP ni credenciales.

## Dónde se guarda

- Las entradas siguen en `audit.jsonl`, con los campos nuevos. Las entradas viejas, sin estos campos, se siguen leyendo con valores vacíos.
- El XML de los errores va en un archivo aparte, `audit-xml.jsonl`, con la clave `id` de la entrada (un UUID nuevo por entrada). Rota a 20 MB y conserva 5 archivos. Así el XML nunca empuja fuera el historial de resumen.

## Interfaz

- **Columna nueva «Correlación»** (los primeros 8 caracteres, completo en el tooltip). Entra en la búsqueda y en el CSV, junto con los demás campos nuevos.
- **Doble clic en una fila, o el botón «Ver detalle»,** abre el diálogo «Detalle de la operación»:
  - Arriba, una ficha con: operación, objeto, nombre, UIDs, resultado y mensaje, HTTP, ms, tamaños, rango, curvas, `OptionsIn`, servidor e ID de correlación con botón «Copiar».
  - **Errores:** dos pestañas, «Enviado» y «Respuesta», con el XML en sangría y fuente monoespaciada, búsqueda, «Copiar» y «Guardar XML…».
    - Si el XML enviado tiene más de 40 filas `<data>`, se muestran las primeras y últimas 20, con una nota de cuántas se omitieron. «Guardar XML…» guarda el archivo completo.
    - Si no hubo respuesta, la pestaña «Respuesta» muestra el error de red.
  - **Correctas:** solo la ficha, con la nota «El XML de las operaciones correctas no se guarda».
  - **Errores cuyo XML ya rotó:** la ficha y la nota «El XML de esta operación ya no está disponible».
- Los eventos de fuentes, como «Fuente callada» o «Fuente reanudada», muestran solo la ficha.

## Restricciones

- El puerto auditor no altera la respuesta y no agrega llamadas.
- La correlación y el status HTTP se obtienen del adaptador httpx; otros puertos los dejan vacíos.
- Las lecturas siguen sin auditarse.

## Queda a criterio del constructor

Nombres internos y la forma de llevar el status y la correlación del adaptador al puerto auditor. Debe ser seguro entre hilos, porque el panel WMLS y las fuentes envían a la vez.
