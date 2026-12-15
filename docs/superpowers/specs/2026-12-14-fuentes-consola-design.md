# Fase 3: probar enlaces, detectar puertos y medir las fuentes WITS0

**Estado:** Aprobada (Jhon, 14-dic-2026, «procede con la fase 3»). Origen: formulario de conexión y consola dual del cliente anterior (`connection_form_widget.py`, `dual_console_widget.py`).

## Intención

Que el operador ponga en marcha un enlace nuevo en campo sin adivinar:
- saber si llegan datos WITS0 antes de guardar la fuente;
- encontrar el puerto COM y la velocidad correctos;
- ver en vivo si la fuente está sana (cadencia, tráfico, última trama);
- guardar la consola para soporte.

## Objetivos

- **Probar enlace** desde el diálogo de fuente, sin guardarla: abre el transporte durante 5 s y dice:
  - qué llegó: bytes, tramas completas, códigos vistos, porcentaje de basura;
  - un veredicto con el siguiente paso: «sin datos», «llegan bytes pero no tramas WITS0», «tramas correctas».
- **Detectar puertos** serie disponibles (descripción y fabricante).
- **Detectar velocidad:** prueba las velocidades y formatos comunes y elige el que produce tramas `&&…!!` válidas. El cliente anterior tenía este botón, pero devolvía siempre 9600 N.
- **Métricas en vivo** por fuente: tramas totales, tramas por segundo y KB/s (ventana de 10 s), tiempo desde la última trama y bytes descartados. Advertencia si pasa más de 3 veces la cadencia habitual sin tramas.
- **Consola:**
  - «Exportar TXT…» con un encabezado (fuente, transporte, fecha UTC y local).
  - «Inyectar trama de prueba» llega a la consola, la tabla y el asistente de mapeo, pero **nunca se envía al servidor** (marcada «[prueba]»).

## No objetivos

- Simular una fuente completa (hay simuladores externos).
- Grabar y reproducir capturas.

## Antiobjetivos

- Escribir datos de prueba en un log real del servidor.
- Bloquear la interfaz mientras se prueba o se detecta. Todo corre en segundo plano y tiene límite de tiempo.
- Abrir un puerto que ya usa una fuente en marcha.

## Enfoques considerados

1. **Dominio puro para el informe y las métricas, y adaptadores para puertos y detección, con la lectura inyectable (elegido).** Se prueba sin hardware.
2. **Portar los widgets del cliente anterior.** Su autonegociación no hacía nada y su inyección contaminaba los logs.
3. **Probar el enlace arrancando la fuente real.** Mezcla la prueba con el envío al servidor.

## Diseño

- **`wits0_ingestion/domain/link_check.py`:** `link_report(chunks, seconds) -> LinkReport`, con veredicto y mensaje. Usa `FrameAssembler`.
- **`wits0_ingestion/domain/metrics.py`:** `StreamMetrics(clock)` con `on_bytes(n)`, `on_frame()` y `snapshot()`; ventana de 10 s.
- **`wits0_ingestion/adapters/serial_tools.py`:**
  - `serial_ports() -> List[PortInfo]` (pyserial `list_ports`; lista vacía y aviso si no está instalado).
  - `detect_serial(port, opener, seconds_per_try) -> Optional[SerialGuess]`. Prueba 9600 8N1, 19200 8N1, 4800 8N1, 38400 8N1, 9600 7E1, 2400 8N1, 57600 8N1 y 115200 8N1, y se detiene en el primero con tramas.
- **`Pipeline`:** `metrics` y `inject(frame_bytes)`. La trama inyectada pasa por la consola y la tabla, pero no por los destinos.
- **`Wits0Controller`:**
  - `test_link(cfg, done, seconds=5)`, que rechaza un puerto o transporte que ya usa una fuente en marcha;
  - `detect_serial(port, done)`;
  - `inject_test_frame(name)`;
  - señal `metrics(name, dict)` cada pulso.
- **Interfaz:**
  - En el diálogo de fuente: «Probar enlace» con el informe en línea; para puerto serie, el puerto como combo editable con «Detectar puertos» y «Detectar velocidad».
  - En el panel: una franja de métricas bajo el título; en la consola, «Exportar TXT…» e «Inyectar trama de prueba».

## Lo que queda al constructor

Textos, tamaños y la forma exacta de la franja de métricas, dentro del estilo Industrial Slate.
