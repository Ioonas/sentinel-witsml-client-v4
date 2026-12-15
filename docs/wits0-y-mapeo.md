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
| Índice de tiempo | Hora de recepción del equipo, código con segundos desde 1970 (UTC), o códigos de fecha `AAMMDD` y hora `HHMMSS` en hora local |
| Canales | Código de 4 dígitos, único y distinto del índice; mnemónico único sin `' " < > / \ & ,` ni espacios; factor y desplazamiento numéricos (`valor × factor + desplazamiento`) |
| Unidades de canal | Fuera del diccionario: aviso que no bloquea (Store API §8.2) |

Al escribir un código conocido en la tabla, el mnemónico, la unidad y la descripción se completan desde el catálogo.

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
