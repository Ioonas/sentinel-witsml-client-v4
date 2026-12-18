# Grabación WITS0, flujo de trabajo, reanudación y primer arranque

Fecha: 2026-12-18 · Estado: aprobado por el usuario («adelante») sobre la propuesta del chat.

## Intención

Los datos WITS0 llegan sin unidad y sin mapear. Hoy, lo que llega mientras una fuente
solo monitorea (sin perfil o sin destino) se pierde: la cola en disco guarda filas ya
mapeadas de un destino. El usuario quiere poder empezar a recibir antes de tener el mapeo,
guardar todo lo que llega, mapearlo después y transmitirlo, además de seguir pudiendo
configurar todo primero. Una guía después de instalar explica los dos caminos; un splash
abre la app como en el cliente viejo. Se cierran también las mejoras pendientes de las
páginas «Cuánto tarda un operador…» y «Nulos WITS…».

## Objetivos

1. **Grabación WITS0 por fuente.** Toda trama que llega a una fuente en marcha (monitoreo
   o envío) se guarda en disco con su hora de llegada: los pares código→valor y la línea
   cruda. Retención configurable (días y MB). No depende del perfil ni del destino.
2. **Dos flujos.**
   - *Recibir primero:* Fuente → Iniciar (graba) → Perfil con lo que llegó → Servidor →
     Destino → **Transmitir**, eligiendo «desde ahora» o «desde lo grabado a partir de [hora]».
   - *Configurar primero:* Servidor → Perfil (plantilla) → Fuente → Destino → Iniciar
     (como hoy; también graba).
   Una fuente que monitorea puede pasar a transmitir sin cortar la recepción.
3. **Envío de lo grabado.** Lo grabado desde la hora elegida pasa por el perfil actual,
   rutas y unidades del destino, en orden de llegada, antes que lo que va llegando. Se
   reparte por tandas en cada pulso para no llenar la memoria. Queda en Auditoría.
4. **Mapear con lo grabado.** El asistente «con lo que está llegando» usa también la última
   trama grabada de la fuente aunque esté detenida.
5. **Reanudar al abrir** (activado por omisión por transmisión): las transmisiones que
   estaban en marcha al cerrar la app (no las detenidas a mano) arrancan solas al abrir,
   con entrada en Auditoría. **Abrir al iniciar Windows** en Configuración (registro
   `HKCU\…\Run`; en otros sistemas, deshabilitado).
6. **Guía inicial** tras instalar (una vez; se vuelve a abrir desde un botón «?»
   de Transmisión) con los dos caminos y qué hace cada paso. **Splash nativo**
   (QPainter, sin QtWebEngine) con anillo, nombre, versión y el paso de carga real.
7. **Primer arranque** (los seis «Conviene»): contraseña en el diálogo del servidor
   (guardada cifrada); servidor del destino preseleccionado (único o último usado); nombre
   «Principal»/«Respaldo»; perfil único preseleccionado en la fuente nueva; nombre del
   perfil desde la plantilla; volver a Transmisión al terminar el asistente abierto desde
   Primeros pasos; abrir en Transmisión si hay transmisiones. Primeros pasos sigue el orden
   *recibir primero* y deja una línea «Te falta: …» hasta poder transmitir.
8. **Repaso a log por tiempo.** En un log de profundidad, las filas de repaso (índice que
   no avanza) y las tramas sin índice se envían a un log por tiempo del mismo pozo y
   wellbore (`<uid>-repaso`, «<nombre> (repaso)»), con TIME (hora de llegada), la
   profundidad como curva y los mismos canales. Por omisión activado por destino.
9. **Ajustes:** Editar destino y Trayectoria con desplazamiento a 1280×720 con tipografía
   grande; barra de error compacta en Transmisión; rangos válidos sugeridos en las
   plantillas (presiones, caudales, peso, torque y RPM ≥ 0); `RowsNotSent` también cada
   hora mientras transmite (solo si cambió).
10. **Validación:** operación simulada que cubre cada caso nuevo y los anteriores; prueba
    en vivo contra la instancia de prueba cuando `WMLS_PASS` esté en el entorno.

## No objetivos / anti-objetivos

- No se cambia la cola por destino (sigue siendo la que garantiza el reenvío).
- No se graba al disco desde la consola de prueba (las tramas de prueba no son datos).
- Anti-objetivo: perder datos reales del pozo o enviarlos dos veces al mismo log. Lo
  grabado que se envía nunca incluye tramas posteriores al momento de pulsar Transmitir
  (esas van por el camino en vivo).
- Barra de estado global y paleta nueva: fuera (decisión del usuario).

## Enfoques

1. **Tramas separadas por canal + línea cruda en SQLite (elegido).** El mapeo se aplica
   al transmitir: se puede cambiar el perfil y reenviar. Igual que la cola, SQLite WAL con
   bloques gzip por turno.
2. Solo bytes crudos: más simple y fiel, pero obliga a decodificar otra vez y descubre
   tarde una trama dañada.
3. Filas ya mapeadas: no sirve sin perfil.

## Diseño

### Dominio y almacenamiento

- `features/wits0_recording/adapters/recording_store.py`: `RecordingStore(path)`; tabla
  `blocks(id, source, first_at, last_at, frames, payload)` con payload gzip de líneas
  JSON `{"t": iso, "f": {código: valor}, "r": crudo}`. Métodos: `append(source, frames)`,
  `summary(source) -> RecordingSummary(frames, first_at, last_at, bytes)`,
  `frames(source, since, until) -> Iterator[(datetime, dict)]` (en orden),
  `last_frame(source) -> dict` (acumulado del último bloque), `prune(now, days, max_bytes)`,
  `delete(source)`, `export_raw(source, path)`.
- `features/wits0_recording/application/recorder.py`: `Recorder(store)` con `add(source,
  received, frame, raw)` seguro entre hilos (lista con lock) y `flush()` que guarda un
  bloque por fuente.
- Settings: `record_wits0: bool = True`, `recording_days: int = 14` (1–365),
  `recording_max_mb: int = 2048` (50–100000), `start_with_windows: bool = False`,
  `guide_seen: bool = False`, `last_server: str = ""`.
- `SourceConfig`: `resume_on_open: bool = True`, `was_running: bool = False`.
- `Destination`: `review_log: bool = True`.

### Controlador

- `Pipeline` recibe `on_frame_received(frame, received, raw)` para el grabador y un
  `Backfill` opcional: iterador de tramas grabadas que `dispatch()` reparte antes que la cola
  en vivo, hasta `BACKFILL_PER_PULSE = 2000` tramas por pulso.
- `Wits0Controller.transmit(name, since: Optional[datetime])`: si la fuente monitorea,
  agrega los emisores al pipeline vivo; si está detenida, la inicia con ellos. Con `since`,
  carga el backfill `[since, ahora)`. Audita `BackfillStarted`/`BackfillDone`.
- `Wits0Controller.stop_sending(name)`: deja de transmitir y sigue grabando.
- El bloqueo del perfil aplica solo a fuentes **transmitiendo** (monitorear no lo bloquea).
- `resume_on_open()`: al abrir, inicia las fuentes con `resume_on_open and was_running`.
  `was_running` se pone en True al iniciar y en False al detener a mano; `stop_all()` al
  cerrar la app no lo cambia. Audita `TransmissionResumed`.
- Cada hora: `RowsNotSent` por destino si los contadores cambiaron.

### Repaso

`DestinationSender` tiene un segundo `LogFeeder` (perfil derivado: índice TIME por hora de
llegada, curva de profundidad con el mnemónico del índice original y los mismos canales)
hacia `<log>-repaso`. `LogFeeder.on_frame` devuelve el motivo del rechazo; las tramas de
repaso o sin índice van al feeder de repaso. Su contador se muestra como «N al log de
repaso» en vez de «sin enviar».

### Interfaz

- Tarjeta Fuente de Transmisión: «Grabando · 2 h 10 min · 7 800 tramas» y menú
  «Exportar lo grabado…», «Borrar lo grabado…».
- Botón **Transmitir** cuando la fuente monitorea y ya tiene perfil y destino; diálogo
  «¿Desde cuándo?» con «Solo desde ahora» y «Desde lo grabado: [fecha y hora]»
  (por omisión, el inicio de lo grabado de hoy); muestra cuántas tramas son.
- Configuración › Grabación WITS0: activar, días, MB, carpeta en uso; Inicio: «Abrir al
  iniciar Windows».
- Guía: diálogo `FlowGuide` con los dos caminos en tarjetas de pasos.

## Lo que decidió el usuario

- Forma 1 y el orden propuesto; reanudar activado por omisión; repaso a log por tiempo;
  él configura la contraseña para la prueba en vivo; las mejoras pendientes se hacen.

## Decisiones del constructor (mías)

- Retención 14 días / 2 GB; grabación activada por omisión.
- Rangos sugeridos ≥ 0 en presiones, caudales, peso, torque y RPM.
- El splash dura lo que tarda en cargar (mínimo 1.2 s), no 3 s fijos.
- `RowsNotSent` cada hora solo si cambió desde la última entrada.
