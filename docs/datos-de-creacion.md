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

## Reglas del servidor para altas (decisión del 14-dic-2026)

Los códigos menores que -1000 son propios del DataStore: el Apéndice A del Store API los reserva para condiciones que el estándar no codifica.

| # | Caso | Servidor | Fuente | Cliente |
|---|---|---|---|---|
| 1 | Unidad de curva fuera del diccionario o deprecada | Se acepta, sin error ni advertencia | Store API §8.2: el diccionario solo se recomienda para la unidad de curva | Aviso que no bloquea Guardar. La unidad de la **curva índice** sí debe ser válida porque viaja en el atributo `uom` de `startIndex`/`endIndex` (`-443`) |
| 2 | `unitList` distinta a `logCurveInfo` | `-452` | XSD `cs_logData` | El cliente arma `unitList` desde las curvas |
| 3 | Filas fuera de orden (en un log decreciente, el orden inverso); en alta y actualización | `-1056` | §6.6.4.3 y §14.2.5.1 | Valida índice estrictamente creciente |
| 4 | Curva índice de tipo texto | `-1057`; se acepta `unknown` | — | Profundidad: numérica o `unknown`; tiempo: `date time` o `unknown` |
| 5 | Intervalo con tope (`mdTop`) mayor que la base (`mdBottom`), en la misma unidad | `-1058`; tope igual a la base es válido (intervalo puntual) | — | Rechaza tope > base; acepta tope = base |
| 6 | Log con filas y sin curvas | `-1059`; sin filas se acepta (el XSD permite `logCurveInfo` vacío) | — | Siempre envía al menos la curva índice |

Los diez escenarios (incluidas las variantes aceptadas) son pruebas de integración en `test_server_creation_rules`, verificadas contra la instancia de pruebas.

**Por qué no hay advertencia en el caso 1:** en `AddToStore`, `SuppMsgOut` lleva el UID y muchos clientes lo leen completo como UID; una advertencia ahí los rompería.

**Reinicio del servidor:** el DataStore se reinició con la base vacía alrededor de las 18:17. Las pruebas de lectura crean sus propios datos `SWC-TEST` si el servidor está vacío.


## Trayectorias: importar el survey (fase 2)

En «Nueva trayectoria» o «Agregar datos» de una trayectoria:

- **Importar archivo…:** acepta Excel (.xlsx, .xlsm), CSV o TXT, y XML WITSML 1.4.1.1.
  - Las columnas se reconocen por alias en español e inglés (MD, Inc/Inclinación, Azi/Azimut, TVD, N/S, E/W, VS, DLS, Tipo).
  - La unidad se toma de la cabecera, por ejemplo «MD (ft)», «Inc (rad)», «DLS (°/100ft)».
  - Si hay títulos antes de la cabecera, se saltan, y se usa la primera hoja con MD, inclinación y azimut.
  - Se avisa de las conversiones (radianes a grados, longitudes a la unidad de la MD, DLS entre °/30 m y °/100 ft).
  - Los tipos de estación no válidos en WITSML (MWD, gyro: son herramientas, no tipos) pasan a «unknown».
- **Completar con curvatura mínima:** calcula TVD, N/S, E/W, sección vertical y DLS solo donde faltan. Lo calculado se ve en cursiva y no reemplaza lo importado. Al agregar estaciones, la última existente es el punto de enlace y la unidad queda fija.
- **Revisión antes de enviar:**
  - Errores, que bloquean: MD repetida o que retrocede, inclinación fuera de 0–180°, azimut fuera de 0–360°, TVD mayor que la MD, MD que no supera la última estación existente.
  - Advertencias: DLS mayor que 10°/30 m (≈10.16°/100 ft), TVD importada que difiere más de 1 m de la calculada, salto de MD de más de 150 m, primera estación sin «tie in point».
  - Los doglegs sospechosos se resaltan en la tabla y en la vista previa (planta y perfil).
- **Campos que se envían:** `md`, `tvd`, `incl`, `azi`, `dispNs`, `dispEw`, `vertSect` y `dls` (dega/30m o dega/100ft), en el orden del XSD `cs_trajectoryStation`.

### Dirección de la sección vertical (investigación, 14-dic-2026)

La sección vertical se calcula sobre una dirección fija tomada del plan del pozo o del objetivo, no sobre el azimut de cierre:

- **Cómo se registra:** los reportes de planeación la dejan en el encabezado («Vertical Section … Direction 184.39°», «Section Plane»), con un origen +N/−S y +E/−W que normalmente es 0.
- **Cómo se calcula:** VS = desplazamiento · cos(azimut VS − azimut de cierre), donde el azimut de cierre es la dirección del cabezal a cada estación.
- **En WITSML 1.4.1.1:** va en `aziVertSect` del encabezado de la trayectoria, con `dispNsVertSectOrig` y `dispEwVertSectOrig` como origen (`grp_trajectory.xsd`).

Lo que hace el cliente:

- «Dirección de la sección vertical» se envía en `aziVertSect`.
- Al agregar estaciones, la dirección se lee de la trayectoria y no se puede editar.
- Sin dirección, se usa el azimut de cierre de la última estación como respaldo, con una advertencia, porque cambia conforme avanza el pozo.

El umbral de dogleg sospechoso se configura en Configuración → Trayectorias. Por omisión es 10°/30 m; en pies se usa su equivalente por 100 ft.
