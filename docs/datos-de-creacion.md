# Datos necesarios para crear objetos

**Fecha:** 14 de diciembre de 2026 · **Estado:** En revisión

Contrato verificado con tres fuentes: los esquemas de escritura WITSML 1.4.1.1 (`generated_write_schemas`), el spec del DataStore v0.9 y pruebas de alta contra la instancia de pruebas con objetos `SWC-TEST`, que se borraron al terminar.

## Flujo de creación

1. **Pozo:** UID y nombre. La zona horaria es opcional.
2. **Wellbore:** el pozo debe existir; si no, el servidor responde `-481`. El cliente lo comprueba antes de enviar.
3. **Log, trayectoria y mudLog:** el wellbore debe existir y el UID no debe estar en uso. El cliente comprueba las dos cosas antes de `AddToStore`.
4. **Agregar datos:** solo a objetos existentes, con `UpdateInStore`; el DataStore rechaza actualizar objetos inexistentes.
5. **Borrar:** de abajo hacia arriba, sin cascada.

## Campos por objeto

| Objeto | Obligatorio por el esquema | Obligatorio por el DataStore | Lo que valida el cliente antes de enviar | Valor por omisión del cliente |
|---|---|---|---|---|
| well | `name` | — | UID sin espacios (máx. 64); `timeZone` con formato `Z` o `±hh:mm` (el servidor responde `-409` a `CST`) | `timeZone` del equipo |
| wellbore | `uidWell`, `nameWell`, `name` | Pozo existente (`-481`) | Pozo existente | `nameWell` = nombre del pozo |
| log | `uidWell`, `uidWellbore`, `nameWell`, `nameWellbore`, `name` | `indexType`, `indexCurve`, una curva cuyo mnemónico coincida con `indexCurve` | Curva índice primero; mnemónicos únicos y sin comas; tipo de dato de la lista `LogDataType`; índice de profundidad numérico con unidad de longitud válida; índice de tiempo tipo `date time`; unidades del diccionario WITSML y no deprecadas; filas del mismo ancho, índice estrictamente creciente; límites `maxDataNodes` y `maxDataPoints` | `indexType` según la elección; UID de curva = mnemónico sin espacios |
| logCurveInfo | `mnemonic`, `typeLogData` | — | Ver log | `typeLogData=double` |
| trajectory | `uidWell`, `uidWellbore`, `nameWell`, `nameWellbore`, `name` | — | Unidad de MD de longitud | `m` |
| trajectoryStation | `typeTrajStation`, `md` | `uom` del diccionario (`-443`) | MD numérica; inclinación 0–180 y azimut 0–360 en `dega`; tipo de la lista `TrajStationType`; UID libre | `unknown`; UID siguiente libre (`S1`, `S2`…) |
| mudLog | `uidWell`, `uidWellbore`, `nameWell`, `nameWellbore`, `name` | — | Unidad de MD de longitud | `m` |
| geologyInterval | `typeLithology`, `mdTop`, `mdBottom` | — | Tope < base; fuente de la lista `LithologySource`; UID libre | `interpreted`; UID siguiente libre (`G1`, `G2`…) |

Las unidades vienen de `ancillary/witsmlUnitDict.xml`: 1290 unidades, de las cuales 78 están deprecadas. El cliente incluye un catálogo derivado en `domain/witsml_units.json`, y el formulario de log las ofrece con autocompletado.

## Cambios en el cliente por esta verificación

- **Validación de unidades:** el cliente rechaza unidades fuera del diccionario o deprecadas. El servidor ya rechazaba con `-443` las de los atributos `uom`.
- **Curva índice:** de profundidad exige unidad de longitud y tipo numérico; de tiempo exige tipo `date time`, sin unidad por omisión.
- **Tipo de estación y fuente de litología** se eligen de las listas WITSML. Antes se enviaban siempre `unknown` e `interpreted`.
- **Mnemónicos con espacios:** el UID de la curva se genera sin espacios. Antes el servidor respondía `-409`.
- **Zona horaria del pozo:** se valida el formato.

## Observaciones del servidor (para confirmar con el equipo del DataStore)

El DataStore aceptó estas altas. El cliente ya las impide, pero otro cliente podría enviarlas:

| Caso | Respuesta | Comentario |
|---|---|---|
| `logCurveInfo/unit` fuera del diccionario (`metros`, `ft/hr`) | `1` | El spec v0.9 dice que las unidades se validan contra el diccionario (`-443`/`-453`). Hoy solo se validan los atributos `uom`. |
| `unitList` distinta a las unidades de las curvas | `1` | Posible inconsistencia entre encabezado y datos. |
| Filas de `logData` fuera de orden de índice | `1` | Confirmar si el servidor las reordena o las guarda así. |
| Curva índice de profundidad con `typeLogData=string` | `1` | Confirmar la regla de negocio. |
| `geologyInterval` con tope mayor que la base | `1` | Confirmar la regla de negocio. |
| Log sin curvas (solo `indexCurve`) | `1` | El texto de error de `-409` sugiere que la curva índice es obligatoria, pero sin curvas se acepta. |
