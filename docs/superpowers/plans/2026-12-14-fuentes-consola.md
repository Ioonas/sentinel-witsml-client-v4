# Probar enlaces, detectar puertos y medir fuentes: plan de implementación

> **Para agentes:** usar superpowers:executing-plans. Los pasos usan casillas (`- [ ]`).

**Objetivo:** probar un enlace antes de guardarlo, detectar el puerto y la velocidad, ver métricas en vivo, exportar la consola e inyectar tramas de prueba sin enviarlas al servidor.

**Arquitectura:** dominio puro (`link_check.py`, `metrics.py`), adaptador de puertos serie con lectura inyectable (`serial_tools.py`), y el controlador y el panel de Fuentes existentes.

**Tecnología:** Python 3.14, PySide6, pyserial (opcional), pytest.

**Diseño:** `docs/superpowers/specs/2026-12-14-fuentes-consola-design.md`

## Restricciones globales

- Duración de «Probar enlace»: 5 s. Ventana de las métricas: 10 s. Aviso de fuente callada: más de 3 veces la cadencia habitual, con un mínimo de 5 s.
- Orden de detección: 9600 8N1, 19200 8N1, 4800 8N1, 38400 8N1, 9600 7E1, 2400 8N1, 57600 8N1, 115200 8N1.
- La trama inyectada nunca llega a los destinos.

## Foco de revisión

1. Probar un puerto que ya usa una fuente en marcha: lo rechaza con un mensaje, sin abrirlo. La prueba va en la tarea 4.
2. pyserial no instalado: «Detectar puertos» lo dice, sin fallar. La prueba va en la tarea 3.
3. Bytes que no forman tramas (velocidad equivocada): el veredicto es «llegan bytes, no tramas», con la sugerencia de revisar velocidad y formato. La prueba va en la tarea 1.
4. Fuente detenida: las métricas dejan de avanzar y no muestran «callada». La prueba va en la tarea 2.
5. Exportar con la consola vacía o pausada: exporta lo que hay, con encabezado. La prueba va en la tarea 5.

### Tarea 1: Informe de enlace

**Archivos:** `features/wits0_ingestion/domain/link_check.py` y `tests/unit/test_link_check.py`.

**Produce:** `LinkReport(verdict, bytes, frames, codes, garbage_pct, message)` y `link_report(chunks: Sequence[bytes], seconds: float) -> LinkReport`, con `verdict` en `"no_data"`, `"no_frames"` o `"ok"`.

**Pruebas:**
- Sin bytes: `no_data`.
- Bytes al azar: `no_frames`, y el mensaje menciona «velocidad».
- Dos tramas: `ok`, con los códigos en orden y el porcentaje de basura.

### Tarea 2: Métricas

**Archivos:** `features/wits0_ingestion/domain/metrics.py` y `tests/unit/test_metrics.py`.

**Produce:** `StreamMetrics(clock)` con `on_bytes(n)`, `on_frame()`, `stop()` y `snapshot() -> dict`. Las claves de `snapshot()` son `frames`, `fps`, `kbps`, `last_age_s`, `silent` y `bytes`.

**Pruebas:**
- `fps` y `kbps` sobre la ventana de 10 s.
- `silent` se activa al pasar más de 3 veces la cadencia habitual (con un mínimo de 5 s).
- Detenida, `silent` es falso.

### Tarea 3: Puertos serie y detección

**Archivos:** `features/wits0_ingestion/adapters/serial_tools.py` y `tests/unit/test_serial_tools.py`.

**Produce:**
- `PortInfo(device, description)`.
- `serial_ports(lister=None) -> List[PortInfo]`, que lanza `SerialUnavailable` si falta pyserial.
- `detect_serial(port, opener, seconds_per_try=1.5) -> Optional[SerialGuess(baudrate, bytesize, parity, stopbits, report)]`.

**Pruebas:**
- Un `opener` falso solo da tramas a 19200 8N1: el resultado es 19200 y se detiene ahí.
- Ninguna velocidad funciona: el resultado es `None`.
- Un `lister` falso se ordena por dispositivo.
- Sin pyserial: `SerialUnavailable`.

### Tarea 4: Pipeline y controlador

**Archivos:** `pipeline.py`, `controller.py` y `tests/ui/test_link_tools.py`.

**Produce:**
- `Pipeline.metrics` y `Pipeline.inject(data: bytes)`.
- `Wits0Controller.test_link(cfg, done)`, `detect_serial(port, done)`, `inject_test_frame(name)` y la señal `metrics(str, dict)`.

**Pruebas:**
- La trama inyectada aparece en `frame` y `raw` con «[prueba]», y los destinos no reciben filas.
- `test_link` con un transporte falso que entrega dos tramas da `ok`.
- `test_link` sobre el puerto de una fuente en marcha da un error sin abrir.
- La señal de métricas se emite en cada pulso.

### Tarea 5: Interfaz

**Archivos:** `sources_panel.py` y `tests/ui/test_link_tools.py`.

**Pruebas:**
- El diálogo tiene «Probar enlace» y muestra el informe.
- En modo serie, el combo de puertos se llena con «Detectar puertos».
- «Detectar velocidad» fija la velocidad y el formato.
- El panel muestra la franja de métricas.
- «Exportar TXT» escribe el encabezado y la consola.
- «Inyectar trama de prueba» avisa que no se envía.
- Capturas.

### Tarea 6: Verificación

- [ ] Suite completa en vivo, prueba de enlace contra el simulador TCP local, documentación, Notion y push.
