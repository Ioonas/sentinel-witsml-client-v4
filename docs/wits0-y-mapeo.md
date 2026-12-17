# Fuentes WITS0 y mapeo de canales

**Fecha:** 14 de diciembre de 2026 · **Estado:** En revisión

## Flujo

Fuente WITS0 (TCP cliente, TCP servidor, UDP o serie) → ensamblador de tramas `&&…!!` → registros por código `RRII` → perfil de mapeo → fila del log → lotes con `UpdateInStore` al log destino.

- **Hilos:** el hilo del socket solo ensambla y encola tramas; nunca espera a la red. Un temporizador de 1 s envía los lotes en otro hilo, uno a la vez.
- **Log destino:** si no existe, se crea con las curvas del perfil. Si existe, debe tener esas curvas, y el envío continúa después de su último índice.
- **Lotes:** como máximo `maxDataNodes` filas y `maxDataPoints` puntos por envío, según lo que declara el servidor.
- **Orden:** una fila cuyo índice no avanza se descarta y se cuenta, porque el servidor la rechazaría con `-1056`. Una trama sin índice válido también se cuenta.
- **Fallos de red o del servidor:** el lote vuelve a la cola y se reintenta en el siguiente pulso, sin perder datos. Al detener una fuente, se envía lo que quedaba en cola.
- **Sin conexión al DataStore** o sin perfil, la fuente solo monitorea.

## Perfil de mapeo

| Campo | Regla |
|---|---|
| Índice de profundidad | Código de 4 dígitos y unidad de longitud del diccionario WITSML |
| Índice de tiempo | Hora de recepción del equipo, código con segundos desde 1970 (UTC), o códigos de fecha `AAMMDD` y hora `HHMMSS` (UTC por omisión, como dice WITS; hora local como opción) |
| Canales | Código de 4 dígitos distinto del índice; un mismo código puede alimentar varias curvas con aviso (módulo `advanced_routing`; sin él es error); mnemónico único sin `' " < > / \ & ,` ni espacios; «Llega en» convertible a «Se envía en» (si no, error); offset numérico (`convertir(valor) + offset`) |
| Unidades de canal | Fuera del diccionario: aviso que no bloquea (Store API §8.2) |

Al escribir un código conocido en la tabla, el mnemónico, la unidad y la descripción se completan desde el catálogo.

## Probar enlaces, puertos serie y métricas (fase 3)

- **Probar enlace** (diálogo de fuente): escucha 5 s con los datos escritos, sin guardar la fuente ni enviar nada al servidor. Responde con uno de estos veredictos:

  | Veredicto | Qué significa |
  |---|---|
  | Sin datos | No llegó nada: revisa la dirección, el puerto o el cable, y el firewall. |
  | Llegan bytes, no tramas WITS0 | En puerto serie, casi siempre es la velocidad o el formato. |
  | Tramas correctas | Muestra la cadencia, los códigos y el porcentaje de basura. |

  No prueba un puerto que ya usa una fuente en marcha.
- **Detectar puertos** lista los puertos serie con su descripción. Requiere pyserial; si falta, lo indica.
- **Detectar velocidad** prueba todas las combinaciones admitidas (8 velocidades × 6 formatos). Empieza por las comunes (9600 8N1, 19200 8N1, 4800 8N1, 38400 8N1, 9600 7E1, 2400 8N1, 57600 8N1 y 115200 8N1) y se queda con la primera que produce tramas. El cliente anterior tenía el botón, pero siempre devolvía 9600 N.
- **Velocidad «Automática»** (fuente serie): al iniciar detecta la velocidad y el formato, los guarda y arranca con ellos; si no encuentra tramas, no inicia y lo explica.
- **Métricas** por fuente, también en solo monitoreo: tramas, tramas por segundo y KB/s en una ventana de 10 s, y tiempo desde la última trama. Si la fuente calla más de 3 veces su cadencia habitual (mínimo 5 s), aparece un aviso. Queda en Auditoría como «Fuente callada» (aviso) y, al volver, como «Fuente reanudada».
- **Consola:**
  - «Exportar TXT…» guarda la consola con un encabezado (fuente, transporte, fecha UTC y local).
  - «Inyectar trama de prueba» muestra una trama marcada «[prueba]» en la consola, la tabla y el asistente de mapeo. **Nunca se envía al servidor** ni cuenta en las métricas. El cliente anterior sí la enviaba a los logs.

## Varios destinos por fuente

Una fuente puede enviar a varios logs y servidores a la vez (en el diálogo de fuente, «Destinos»). Cada destino tiene:

- **Servidor:** la conexión del panel Servidor WMLS u otro servidor con su URL y cuenta.
- **Log destino:** pozo, wellbore y log (se crea si no existe).
- **Canales:** todos los del perfil o solo algunos.
- **Desplazamiento de profundidad:** se suma al índice.
- **Pausa:** se puede pausar el destino sin quitarlo.

«Probar» comprueba la cuenta, el pozo, el wellbore y si el log existe.

Cada destino envía por su cuenta: tiene su propia cola de hasta 500,000 filas, un envío a la vez, y hasta 8 destinos envían en paralelo. Así, un servidor caído no frena a los demás. Comportamiento ante fallos, según la especificación del DataStore (§8.1):

| Fallo | Qué hace el destino |
|---|---|
| HTTP 401/403 (cuenta o contraseña) | Se detiene tras **un** intento, para no acumular los 5 fallos que bloquean la cuenta 15 minutos. Se reanuda con «Contraseña…» o «Reintentar». |
| HTTP 429/503 | Espera el `Retry-After`; si no viene, espera exponencial. |
| Red o timeout | Espera exponencial de 2 s a 60 s; el lote vuelve a la cola. |
| Rechazo WMLS (código negativo) | Se detiene con el mensaje; el lote queda en cola hasta «Reintentar». |
| Panel desconectado | Los destinos con la conexión del panel esperan y reintentan sin perder la cola. |

Las contraseñas de otros servidores se guardan, si así se elige, en `secrets.json`, cifradas con Windows DPAPI para el usuario actual (propuesta técnica del ecosistema). Nunca se guardan en `config.json`. Si no se eligió guardarla, la contraseña dura solo la sesión.

El segundo destino en adelante requiere el módulo `multi_server`. Las configuraciones anteriores, con un solo log, se migran a un destino «Principal».

## Asistente de mapeo

Botón «Asistente…» del panel de Mapeo. Tres pasos:

1. **Origen.** Crear un perfil nuevo o agregar canales al perfil abierto. Los canales salen de una plantilla de servicio, de lo que está llegando de una fuente (última trama de cada código) o del catálogo WITS0 completo.
2. **Canales.** El índice está arriba (tipo, código, mnemónico y unidad). Cada fila muestra:
   - unidad de origen y unidad destino; solo se ofrecen las unidades convertibles;
   - calibración, valor en vivo y valor que se enviará;
   - estado: Índice, ✓ correcto, ⚠ revisar o ✗ error, con el motivo.

   Los códigos que ya están en el perfil abierto se ocultan y no se duplican.
3. **Revisión.** Hallazgos por severidad. Al hacer doble clic en uno, el asistente vuelve a su fila. Aplicar se habilita cuando no quedan errores.

Si el perfil es nuevo, se agrega a la lista. Si se agregaron canales al perfil abierto, queda con cambios sin guardar para que lo revises.

**Conversión de unidades.** Los factores salen de `ancillary/witsmlUnitDict.xml` (WITSML 1.4.1.1), generados con `tools/gen_conversions.py` en `features/channel_mapping/domain/witsml_conversions.json`. Se incluyen el factor, la fracción y las fórmulas lineales, por ejemplo la temperatura; no se incluyen las unidades obsoletas.

El asistente guarda en cada canal la unidad en que llega y la de envío; su «Offset» se suma después de convertir, en la unidad de envío. Ver «Unidades y calibración» en `docs/mapeo-de-canales.md`. Requiere el módulo `uom_conversion`.

## Exportar, importar y migrar perfiles (fase 4)

Botones «Importar…» y «Exportar» del panel de Mapeo.

- **Exportar.** «Este perfil…» o «Todos los perfiles…» a un JSON con `format: "sentinel-witsml-client-v4/mapping-profiles"` y `version: 1`. No lleva contraseñas ni datos de conexión.
- **Importar.** Acepta:
  - el JSON de v4;
  - el JSON «2.0» y el CSV (`channel,source_channel,mnemonic,uom,description,index_role,offset`) del cliente anterior;
  - la base `sentinel_store.db` del cliente anterior, abierta en solo lectura. Cada pestaña de una conexión se vuelve un perfil y cada conexión una fuente WITS0 (TCP cliente o servidor, UDP o serie).
- **Resumen antes de importar.** Se marca qué perfiles y fuentes entran. Cada perfil muestra «listo» o el primer problema en la misma fila. Las notas explican las conversiones:
  - unidades heredadas corregidas, como `unitless` → `Euc` o `ft/hr` → `ft/h`;
  - índices de tiempo con el código 0199;
  - conexiones con varias pestañas.
- **Nombres repetidos.** Un perfil que ya existe no se sobrescribe; entra como «(importado)» o «(importado N)».
- **Fuentes importadas.** Entran sin destinos (solo monitoreo). Los destinos y sus contraseñas se agregan en «Fuentes WITS0».

## Tendencia por código

La tabla «Última trama» de cada fuente tiene la columna Tendencia: una micrográfica con los últimos 60 valores numéricos de cada código. El tooltip da mínimo, máximo y cantidad. Los valores de texto no se grafican. El historial se lleva para todas las fuentes, aunque no estén seleccionadas.

## Catálogo heredado

El catálogo de 127 códigos y los 12 perfiles de servicio vienen del cliente anterior, con estas correcciones:

| Antes | Después | Motivo |
|---|---|---|
| `deg` | `dega` | `deg` no está en el diccionario WITSML |
| `deg/30m` | `dega/30m` | Ídem |
| `ton` | `Mgf` | Tonelada-fuerza métrica; `ton` no existe |
| `unitless` | `Euc` | Adimensional de WITSML |
| `date time` como unidad | sin unidad | No es una unidad |
| `1719` marcado como tiempo | Se decide por la unidad | En el perfil de cementación `1719` es densidad (`CDIA`, g/cm3) |

## Configuración local

`config.json` en la carpeta de datos de la aplicación (`%APPDATA%` en Windows). Guarda fuentes, perfiles, URL y cuenta del servidor; **nunca el secreto**. La escritura es atómica, y si el archivo se daña se renombra a `.corrupto` y la aplicación arranca con valores por omisión.

## Verificación

- Pruebas de transporte con sockets reales en `localhost`: TCP cliente con reconexión, TCP servidor y UDP.
- Extremo a extremo (`tests/integration/test_live_wits0.py`): un simulador TCP envía 121 tramas en trozos de 7 bytes. El log leído de vuelta tiene 120 filas, se descarta 1 fuera de orden y el factor se aplica (12000 × 0.001 = 12).
- Recorrido con la aplicación completa: perfil desde la plantilla `Depth_RN` con 5 canales activos, fuente TCP y 60 filas enviadas y leídas de vuelta. Se limpiaron los objetos `SWC-TEST` y se confirmó que la configuración no contiene el secreto.

## Hora en las tramas (investigación del 14-dic-2026)

- **Especificación WITS:** los ítems 5 (fecha) y 6 (hora) son comunes a todos los registros (`0105`/`0106` en el registro 1, `0205`/`0206` en el 2, etc.). La fecha va como entero `AAMMDD`, la hora como `HHMMSS`, y **UTC** es la referencia común. La fecha no debería retroceder, pero el estándar no lo garantiza. Fuente: Petrospec Technologies, *WITS Item Descriptions*.
- **Pason** (guía WITS, rev. 40): todos los valores viajan como flotantes (`####.##`); el registro 01 se envía por tiempo y el 02 por profundidad. El cliente acepta `10404.00` y `1015.00` (sin ceros a la izquierda).
- **Cliente anterior:** no convertía la hora. Enviaba el valor crudo del canal de tiempo como índice y, si faltaba, la hora de recepción con desfase fijo `-06:00`. Su conversor de fechas (`TimestampSanitizer`) asumía hora local, pero ningún módulo lo usaba.
- **En tu carpeta de documentos** no hay capturas de tus equipos ni la especificación WITS.

**Decisión en el cliente:** fecha y hora en UTC por omisión, con opción de hora local por perfil. Para confirmarlo con tus equipos, el panel *Fuentes WITS0* muestra la hora de cada trama y su diferencia con el reloj del equipo, y avisa cuando la diferencia es casi de horas exactas (señal de otra zona horaria).

## Cola en disco

Desde el 15-dic-2026, las filas de cada destino esperan en una cola en disco con gzip, con alertas de volumen y cuarentena. Ver `docs/cola-de-transmision.md`.
