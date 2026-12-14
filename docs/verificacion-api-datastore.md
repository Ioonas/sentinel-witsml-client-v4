# Verificación del cliente contra la API WMLS del DataStore

**Fecha:** 14 de diciembre de 2026 · **Estado:** Aprobada
**Servidor:** Sentinel RT&WS WITSML DataStore 1.0.3 (instancia de pruebas, `https://www.witsml.sentinel.com.mx/witsml`)
**Cuenta:** `wcat` (escrituras autorizadas solo con prefijo `SWC-TEST` y limpieza)

## Documentos usados

- *WITSML STORE API v1.4.1.1* (julio 2014): §3.3, §4.2.4, §6.1.7, §6.2 a §6.8, §6.6.5 (SQ-001 a SQ-018), apéndice A.
- *WMLS.WSDL* del paquete de API 1.4.1.1.
- Paquete de datos WITSML 1.4.1.1: `generated_write_schemas` para validar el XML de escritura del cliente.
- *Sentinel-RTWS-WITSML-DataStore-Spec-v0_9.md*, *Certificacion_StoreAPI_WITSML.pdf* y *sentinel_ecosystem_technical_proposal.md*.

## Resultado

El cliente consume la API completa que declara GetCap: las 7 funciones, los 5 objetos de datos y `changeLog` en lectura.

| Suite | Resultado |
|---|---|
| Unitarias (`tests/unit`) | 50 pasan, incluidas 8 validaciones contra los XSD oficiales |
| Integración contra el DataStore (`tests/integration`) | 14 pasan; 4 defectos del servidor documentados como `xfail` |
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
| trajectory | Sí | Sí, por tramos; `station-location-only` | Agregar estaciones | Sí | **Bloqueado** (defecto D-2) |
| mudLog | Sí | Sí, por tramos | Agregar intervalos | Sí | Intervalo `geologyInterval` |
| changeLog | — | SQ-016, SQ-017, SQ-018 | — | — | — |

### OptionsIn y transporte

- `returnElements`: `id-only`, `all`, `header-only`, `data-only`, `station-location-only`, `latest-change-only`, verificados.
- `maxReturnNodes`, `requestLatestValues` (tope `maxRequestLatestValues` de GetCap) y `requestObjectSelectionCapability`, verificados.
- `requestPrivateGroupOnly` e `intervalRangeInclusion`: implementados y validados localmente; sin dato de prueba en el servidor.
- Compresión de solicitud: no se usa, porque el servidor no declara `compressionMethod`.
- Las opciones se validan antes de enviarse (palabras clave por función y valores).
- Encabezados: Basic, `SOAPAction`, `User-Agent` (Store API §6.5.2) y `Accept-Encoding: gzip`. Respuesta gzip confirmada.
- Continuación `+2`: se pide desde el último índice y se descartan las filas de frontera repetidas, conservando índices duplicados legítimos.

## Defectos del DataStore encontrados

| ID | Defecto | Referencia | Impacto | Medida en el cliente |
|---|---|---|---|---|
| D-1 | Una consulta de log con solo `startIndex` (o solo `endIndex`) se trata como un punto exacto | §6.6.4 y §6.5.4.1 | Rompe la continuación `+2` y SQ-014; riesgo de certificación | Al recibir `+2`, cierra el rango con el `endIndex` del encabezado |
| D-2 | Borrar una `trajectoryStation` borra la trayectoria completa | §6.5.4.1 | Pérdida de datos | Bloquea el borrado de estaciones contra DataStore 1.0.3 (`UnsafeOperationError`) |
| D-3 | `GetCap` sin `dataVersion` responde `1` | §6.3.2 (`-424`) | Conformidad | Siempre envía `dataVersion` |
| D-4 | Acepta palabras clave de `OptionsIn` desconocidas | §6.1.7 (`-440`/`-442`) | Conformidad | Valida opciones antes de enviar |

Cada defecto tiene una prueba en `tests/integration` marcada `xfail(strict=True)`. Cuando el servidor se corrija, la prueba fallará como XPASS para avisar que hay que quitar la marca y, en D-2, el bloqueo del cliente.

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
$env:WITSML_XSD_DIR = "<ruta>\WITSML_v1.4.1.1_Data_Schema\witsml_v1.4.1.1_data\generated_write_schemas"
$env:WMLS_URL = "https://www.witsml.sentinel.com.mx/witsml"
$env:WMLS_USER = "<cuenta de pruebas>"
$env:WMLS_PASS = "<secreto>"
$env:WMLS_ALLOW_WRITES = "1"   # solo contra la instancia de pruebas
pytest -rxX
```

## Decisiones (14 de diciembre de 2026)

- **D-1 y D-2:** el DataStore los corrige en una actualización posterior. Mientras tanto, el cliente mantiene el cierre de rango con el encabezado (D-1) y el bloqueo del borrado de estaciones (D-2). Las pruebas `xfail(strict=True)` avisarán cuando el servidor se corrija; entonces se quitan la marca y el bloqueo.
- **maxDataPoints de log:** se usa el valor actual del servidor, 920 000. El cliente lo lee de GetCap en cada conexión, así que no requiere cambio de código.
- **mudLog:** dentro del alcance, como ya indica el spec v0.9 de Notion. La copia local del spec es anterior.
