# Verificación del cliente contra la API WMLS del DataStore

**Fecha:** 14 de diciembre de 2026 · **Estado:** Aprobada
**Servidor:** Sentinel RT&WS WITSML DataStore 1.0.3 (instancia de pruebas, `https://www.witsml.sentinel.com.mx/witsml`)
**Cuenta:** `wcat` (escrituras autorizadas solo con prefijo `SWC-TEST` y limpieza)

## Documentos usados

- *WITSML STORE API v1.4.1.1* (julio 2014): §3.3, §4.2.4, §6.1.7, §6.2 a §6.8, §6.6.5 (SQ-001 a SQ-018), apéndice A.
- *WMLS.WSDL* del paquete de API 1.4.1.1.
- Paquete de datos WITSML 1.4.1.1: `xsd_schemas` valida el XML de escritura del cliente (pozo, rama, log, trayectoria y mudLog). `generated_write_schemas` solo trae pozo, rama y log; trayectoria y mudLog no están ahí.
- *Sentinel-RTWS-WITSML-DataStore-Spec-v0_9.md*, *Certificacion_StoreAPI_WITSML.pdf* y *sentinel_ecosystem_technical_proposal.md*.

## Resultado

El cliente consume la API completa que declara GetCap: las 7 funciones, los 5 objetos de datos y `changeLog` en lectura.

| Suite | Resultado |
|---|---|
| Unitarias (`tests/unit`) | 581 pasan con `WITSML_XSD_DIR` y `WITSML_SCHEMA_DIR` configuradas: 10 validaciones de escritura y 32 de conformidad por operación contra los XSD oficiales. Sin esas variables, 549 pasan y 32 se omiten |
| Integración contra el DataStore (`tests/integration`) | 19 pasan; sin defectos abiertos del servidor |
| Restos `SWC-TEST` en el servidor | Ninguno |

### Funciones

| Función | Cliente | Verificado en vivo |
|---|---|---|
| WMLS_GetVersion | `StoreClient.version` | Sí (`1.4.1.1`) |
| WMLS_GetCap | `load_capabilities`, siempre con `dataVersion=1.4.1.1` | Sí |
| WMLS_GetBaseMsg | `base_message` | Sí |
| WMLS_GetFromStore | consultas SQ y lectura por tramos | Sí |
| WMLS_AddToStore | `add`, devuelve el UID generado | Sí |
| WMLS_UpdateInStore | `update`; verifica existencia antes en `WellService` | Sí |
| WMLS_DeleteFromStore | `delete`, sin cascada | Sí |

### Objetos × operaciones

| Objeto | Crear | Leer | Actualizar | Borrar objeto | Borrar sub-nodos |
|---|---|---|---|---|---|
| well | Sí | Sí | Sí | Sí | — |
| wellbore | Sí | Sí | Sí | Sí (`-432` con hijos) | — |
| log (profundidad y tiempo) | Sí | Sí, por tramos | Append; curvas omitidas quedan nulas | Sí | Filas por rango y curva completa |
| trajectory | Sí | Sí, por tramos; `station-location-only` | Agregar estaciones | Sí | Estación por uid |
| mudLog | Sí | Sí, por tramos | Agregar intervalos | Sí | Intervalo `geologyInterval` |
| changeLog | — | SQ-016, SQ-017, SQ-018 | — | — | — |

### OptionsIn y transporte

- `returnElements`: `id-only`, `all`, `header-only`, `data-only`, `station-location-only`, `latest-change-only`, verificados.
- `maxReturnNodes`, `requestLatestValues` (tope `maxRequestLatestValues` de GetCap) y `requestObjectSelectionCapability`, verificados.
- `intervalRangeInclusion`: implementado; sin dato de prueba en el servidor.
- `requestPrivateGroupOnly`: verificado (D-5 corregido).
- Compresión de solicitud: no se usa, porque el servidor no declara `compressionMethod`.
- Las opciones se validan antes de enviarse (palabras clave por función y valores).
- Encabezados: Basic, `SOAPAction`, `User-Agent` (Store API §6.5.2) y `Accept-Encoding: gzip`. Respuesta gzip confirmada.
- Continuación `+2`: se pide desde el último índice y se descartan las filas de frontera repetidas, conservando índices duplicados legítimos.

## Defectos del DataStore

| ID | Defecto | Referencia | Estado |
|---|---|---|---|
| D-1 | Una consulta de log con solo `startIndex` (o solo `endIndex`) se trataba como un punto exacto | §6.6.4 y §6.5.4.1 | **Corregido** el 14-dic-2026 |
| D-2 | Borrar una `trajectoryStation` borraba la trayectoria completa | §6.5.4.1 | **Corregido** el 14-dic-2026 |
| D-3 | `GetCap` sin `dataVersion` respondía `1` | §6.3.2 (`-424`) | **Corregido**: responde `-424` |
| D-4 | Aceptaba palabras clave de `OptionsIn` desconocidas | §6.1.7 (`-440`/`-442`) | **Corregido**: responde `-440` |
| D-5 | Rechazaba `requestPrivateGroupOnly` con `-440` | §6.6.2.1 ("A server MUST support this option") | **Corregido** el 14-dic-2026 |

Con D-1 y D-2 corregidos se retiraron del cliente el cierre de rango con el encabezado y el bloqueo del borrado de estaciones. Las cinco sondas quedan como pruebas normales para detectar regresiones del servidor.

Nota sobre D-5: el mensaje de `-440` lista `dataVersion` entre las opciones admitidas por `WMLS_GetFromStore`, aunque el Store API solo la define para `WMLS_GetCap`.

**Corregido en el servidor:** un wellbore sin `nameWell` ahora se rechaza con `-409`. En noviembre se aceptaba.

## Diferencias entre documentos y servidor

| Tema | Spec v0.9 / guía de certificación | Servidor (GetCap actual) |
|---|---|---|
| `mudLog` | Fuera de alcance en la copia local v0.9; dentro del alcance en el spec v0.9 de Notion | Declarado en las cuatro funciones |
| `cascadedDelete` | `false` (D-18) | `true`, pero responde `-432` sin cascada |
| `maxDataPoints` de log | 3 000 000 (D-17); la guía de certificación dice 100 000 | 920 000 (valor adoptado) |

## Corrección en el cliente

El XML de `wellbore` y `log` no cumplía el write schema: faltaban `nameWell` y `nameWellbore`. Ahora los cinco constructores validan contra los XSD oficiales.

## Cómo repetir la verificación

```powershell
$env:WITSML_XSD_DIR = "<ruta>\WITSML_v1.4.1.1_Data_Schema\witsml_v1.4.1.1_data\xsd_schemas"
$env:WITSML_SCHEMA_DIR = "<ruta>\WITSML_v1.4.1.1_Data_Schema\witsml_v1.4.1.1_data"
$env:WMLS_URL = "https://www.witsml.sentinel.com.mx/witsml"
$env:WMLS_USER = "<cuenta de pruebas>"
$env:WMLS_PASS = "<secreto>"
$env:WMLS_ALLOW_WRITES = "1"   # solo contra la instancia de pruebas
pytest -rxX
```

## Decisiones (14 de diciembre de 2026)

- **D-1 y D-2:** el DataStore los corrigió el mismo día; se verificaron y se retiraron las medidas del cliente.
- **maxDataPoints de log:** se usa el valor actual del servidor, 920 000. El cliente lo lee de GetCap en cada conexión, así que no requiere cambio de código.
- **mudLog:** dentro del alcance, como ya indica el spec v0.9 de Notion. La copia local del spec es anterior.

## Pregunta abierta

Ninguna.
