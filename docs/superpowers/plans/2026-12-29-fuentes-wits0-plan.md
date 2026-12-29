# Fuentes WITS0: revisión, consola y caché: plan de implementación

> **Estado:** Aprobada el 2026-12-29. Implementada y verificada (ver «Resultados de implementación»); sin commit.
> **Para ejecución:** seguir las tareas en orden; cada una empieza con una prueba que falla.

**Objetivo:** revisar la recepción WITS0 (TCP servidor, TCP cliente, UDP y serie) y la interfaz de Fuentes; mejorar la consola (colores, pausa, auto-scroll); retirar la inyección de tramas de prueba; asegurar que los datos sobreviven a una caída del servidor WMLS.

**Arquitectura actual:** `features/wits0_ingestion/adapters/transports.py` (cuatro transportes), `application/pipeline.py` (recepción → tramas), `presentation/sources_panel.py` (consola `QPlainTextEdit`, `CONSOLE_LINES = 2000`), `presentation/controller.py` (orquestación). Caché: cola en disco `features/transmission_queue` (por fuente y destino) y grabación WITS0 `features/wits0_recording` (tramas crudas). La grabación se activa con `config.settings.record_wits0` (leído en `controller.py` línea 948).

## Hallazgos de la revisión

1. **Pausa:** `_on_raw` descarta el texto mientras `_paused` es verdadero. Nada se recupera al reanudar.
2. **Consola sin colores ni mensajes del sistema:** solo llega texto de datos. Conexión, desconexión y reintento no aparecen.
3. **Auto-scroll:** no hay control; depende del comportamiento por omisión de Qt.
4. **Inyección:** botón «Inyectar trama de prueba», `controller.inject_test_frame`, `pipeline.inject`, y pruebas en `tests/ui/test_link_tools.py` y `tests/unit/test_pipeline_backfill.py`.
5. **Caché:** la cola en disco guarda filas cuando el servidor no responde y las reintenta (estado `WAITING`). La grabación guarda tramas crudas y `backfill` las reenvía. Falta probar ambos flujos de extremo a extremo.
6. **Grabación opcional:** depende de `record_wits0`. Si el operador no la activa, una caída del equipo WITS0 no deja respaldo.
7. **Cobertura:** `tests/unit/test_wits0_transports.py` prueba TCP cliente, TCP servidor y UDP. **La recepción serie no tiene prueba.**

## Decisiones

- **D1 (colores), decidida:** paleta «SCADA Dark» del usuario, con estos roles en la consola:

| Rol | Hex | Uso | Contraste sobre #0B0F14 |
|---|---|---|---|
| Fondo consola | #0B0F14 | área de log | base |
| Superficie | #121821 | cabecera y separadores de panel | n/a |
| Separadores | #222C3A | divisiones sin ruido | n/a |
| Datos (cuerpo) | #D6DEE8 | líneas de datos | 14.16:1 |
| Metadatos | #6E7D91 | hora, socket, bytes; mensajes del sistema atenuados | 4.58:1 (apenas cumple 4.5:1; solo texto pequeño secundario) |
| Delimitadores WITS0 | #58A6FF | `&&` y `!!` | 7.61:1 |
| Códigos de canal | #79C0FF | identificadores de 4 dígitos | 9.88:1 |
| Advertencia | #F59E0B | desfase, reintento, datos atrasados | 8.95:1 |
| Error | #F85149 | trama truncada, desconexión por fallo | 5.73:1 |
| OK | #2ECC71 | conexión establecida, ACK | 9.14:1 |

  Reglas de la paleta que aplico: ERR y WARN con un borde izquierdo de 3 px o un distintivo compacto, nunca el fondo de la línea completa. Mono: JetBrains Mono, Cascadia Mono, Consolas (`FONT_MONO` ya existe en `tokens.py`).
  **Mi decisión:** la paleta es solo para tema oscuro. El tema claro usa los mismos roles con los tokens claros existentes (mi llamada; se muestra en las capturas).
  **Fuera de alcance:** la vista dual cruda/decodificada que sugiere la paleta. No está en la petición; si la quiere, es una tarea aparte.

- **D2 (pausa), decidida:** mientras está pausada se retienen hasta **10 000 líneas**. Al reanudar, se vuelcan a la consola. Si hubo más de 10 000, la consola muestra las más nuevas y aparece una línea «N líneas omitidas durante la pausa». **Exportar** entrega **todos** los datos, incluidos los omitidos: sale de la grabación, no de la consola (ver D3).
  **Mi llamada:** los mensajes del sistema también se exportan, desde un registro de eventos en la misma base de la grabación, para que el archivo tenga datos y contexto.

- **D3 (grabación siempre activa), decidida:** la grabación WITS0 corre siempre para toda fuente, sin configuración. Se quita `record_wits0` de Configuración y del código que lo lee. Se conservan los límites de días y tamaño que ya existen. Es la base del respaldo de exportación y de la recuperación de la caché.

## Tareas

### Tarea 1: Revisión de funciones de recepción (sin cambios de código)
**Archivos:** `adapters/transports.py`, `adapters/serial_tools.py`, `tests/unit/test_wits0_transports.py`.
- Matriz por transporte (TCP servidor, TCP cliente, UDP, serie) × estado (conectar, caer, rechazado, reconectar, ráfaga de datos). Para cada celda: comportamiento actual, prueba existente o faltante.
- **Entregable:** tabla de hallazgos en Notion. Sin commit.

### Tarea 2: Revisión de interfaz y ventanas emergentes
**Archivos:** `presentation/sources_panel.py`, `presentation/destination_dialog.py`, `presentation/controller.py`.
- Revisar cada diálogo (fuente nueva, editar, destino) con fuente grande y en 1280×720. Registrar hallazgos; no se corrigen aquí.

### Tarea 3: Retirar la inyección de tramas de prueba
**Archivos:** `sources_panel.py` (botón, tooltip, conexión), `controller.py` (`inject_test_frame`), `pipeline.py` (`inject`), `tests/ui/test_link_tools.py`, `tests/unit/test_pipeline_backfill.py`.
- Prueba primero: `test_no_inject_button_or_method` comprueba que no existen el botón, `inject_test_frame` ni `pipeline.inject`.
- Quitar el código; ajustar las dos pruebas que lo usan sin cambiar lo que prueban.
- Verificación: `grep -rn "inject\|\[prueba\]"` sin resultados en el código.

### Tarea 4: Colores de consola (D1)
**Archivos:** `ui/styles/tokens.py` (roles de consola), `presentation/console_format.py` (nuevo), `sources_panel.py`.
- `classify(kind) -> formato` como función pura, en `tests/unit/test_console_format.py`. Tipos: `data`, `raw_delimiter`, `channel`, `system`, `warning`, `error`, `ok`.
- `_on_raw` recibe el tipo. El controlador emite mensajes del sistema (conexión, desconexión, reintento, error) con tipo `system`, `warning`, `error` u `ok`.
- Prueba: una línea de sistema tiene formato distinto a una de datos; un error usa borde izquierdo y no fondo completo.

### Tarea 5: Pausa con buffer de 10 000 líneas (D2)
**Archivos:** `presentation/console_buffer.py` (nuevo), `sources_panel.py`.
- `ConsoleBuffer`: cola acotada a 10 000 con conteo de omitidas. Prueba unitaria sin Qt.
- Al pausar, las líneas van al buffer; al reanudar, se vuelcan y, si hubo omitidas, aparece la línea de aviso.
- Prueba: 25 000 líneas durante la pausa → la consola muestra las 10 000 más nuevas y el aviso «15000 líneas omitidas».

### Tarea 6: Auto-scroll con interruptor
**Archivos:** `sources_panel.py`, `ui/layout_memory.py`.
- Casilla «Seguir datos nuevos», activa por omisión; se recuerda en `layout.json`.
- Activa: la vista baja al final con cada línea, salvo en pausa. Inactiva: la posición se conserva al llegar datos.
- Pruebas: con interruptor activo la barra queda al máximo; con interruptor inactivo la posición no cambia.

### Tarea 7: Grabación siempre activa (D3)
**Archivos:** `features/wits0_recording/…`, `features/configuration/…` (quitar el control), `controller.py` (línea 948), pruebas de Configuración.
- Prueba primero: `test_recording_always_on` comprueba que la grabación se escribe sin ninguna configuración y que no existe el control `record_wits0`.
- Quitar el control y la lectura; conservar límites de días y MB.
- Migración: una configuración vieja con `record_wits0 = false` se ignora sin error.

### Tarea 8: Caché y recuperación con el servidor WMLS caído
**Archivos:** `application/fanout.py`, `features/transmission_queue/…`, `tests/integration/test_outage_recovery.py` (nuevo, servidor simulado).
- Escenario: el servidor simulado cae a mitad de un flujo, siguen llegando tramas, el servidor vuelve.
- Verificar: filas en cola mientras cae; envío en orden al volver; sin duplicados; sin pérdida al reiniciar la aplicación; tramas de la caída presentes en la grabación.
- Solo servidores simulados. No se toca el servidor de pruebas real.

### Tarea 9: Exportación completa
**Archivos:** `presentation/sources_panel.py` (botón «Exportar TXT…»), `features/wits0_recording/…`, `tests/ui/test_export_full.py` (nuevo).
- Exportar lee la grabación por fuente y rango, más el registro de eventos del sistema (mi llamada de D2).
- Prueba: con 25 000 líneas pausadas, el archivo tiene las 25 000 y los mensajes del sistema, en orden de llegada.

### Tarea 10: Pruebas de transporte serie
**Archivos:** `tests/unit/test_wits0_transports.py`.
- Recepción serie con puerto simulado, igual que UDP; desconexión y reconexión del puerto.

### Tarea 11: Integración y verificación
- Suite completa en verde.
- Capturas 1280×720 de la consola en oscuro y claro: con datos, con mensajes del sistema y en pausa.
- Medición: ráfaga de 2000 líneas por segundo durante 10 s, antes y después de la pausa.
- Notion: P-12 con commits por tarea; lo que no se pudo verificar en Windows queda pendiente.

## Orden y dependencias

Tareas 1 y 2 (revisión) → 3 (retiro) → 4, 5, 6 (consola) → 7 (grabación siempre activa) → 8 (caché) → 9 (exportación) → 10 (serie) → 11.
La 9 depende de la 7. La 8 depende de la 7.

## Fuera de alcance

- Vista dual cruda/decodificada (sugerida por la paleta).
- Cambios en el servidor WMLS.
- Migración de tablas a modelo (P-07 Q1).
- Página Sistema (al final, con licencias).

---

## Resultados de implementación (2026-12-29)

Estado: **implementado y verificado en esta sesión; sin commit** (se hace cuando lo pidas). Suite: 924 pasan, 47 omitidas.

### Hallazgos de las tareas 1 y 2 (revisión)

| Transporte | Estado | Hallazgo | Acción |
|---|---|---|---|
| TCP cliente | reconecta al rechazo y al cierre | sin prueba de ráfaga; espera fija (`reconnect_s`) | ninguna |
| TCP servidor | atiende un emisor a la vez | sin prueba de segundo emisor | ninguna (fuera de alcance) |
| UDP | sin conexión | bind fallido → error, sin reintento | ninguna |
| Serie | **no reconectaba**: un puerto desconectado terminaba en error | sin prueba | corregido (tarea 10) |

- **Diálogo de fuente** (render 1280×720, tema claro): el grupo «Envío al servidor (opcional)» reserva ~200 px vacíos cuando no hay perfil, y el mensaje «La fuente necesita un nombre» queda lejos del campo. **Pendiente de pulir** (no se corrige en este lote).
- **Diálogo de destino**: no se renderizó en esta sesión; pendiente.
- La captura de «oscuro» del diálogo salió en claro (error al nombrar el archivo); el render oscuro del diálogo sigue pendiente.

### Decisiones tomadas durante la implementación

- **Consola**: `CONSOLE_LINES` = 10 001 (las 10 000 retenidas en pausa más el aviso de omitidas). Antes eran 2 000: sube la capacidad de la consola en vivo.
- **Colores**: la función pura `console_format.segments` decide el color de cada trozo. Advertencias y errores llevan la marca `▌ ` (aproximación del borde izquierdo: `QTextBlockFormat` no tiene borde por bloque).
- **Estado → consola**: `status_notice` convierte cada cambio de estado en un mensaje. La consola lo muestra y la grabación lo guarda (`_record_status`), así que la exportación también lo incluye.
- **Cambio de fuente**: el buffer de pausa se vacía. Las líneas retenidas eran de la fuente anterior.
- **Exportación**: sale de la grabación, no de la consola. Incluye todas las tramas (cuerpo crudo de cada trama) y los mensajes del sistema, en orden de tiempo. **No incluye** las líneas sueltas que la consola muestra sin ser trama completa (ruido o fragmentos).
- **Grabación siempre activa**: se quita `record_wits0`. Una configuración vieja con esa clave carga sin error: `Settings` ignora las claves que ya no existen (antes habría movido el archivo a `.corrupto` y perdido toda la configuración).
- **Servidor simulado**: `FakeWmls` guarda el XML con que se creó cada log y lo devuelve al consultarlo de nuevo. Sin esto, un reinicio fallaba porque el log parecía no tener curvas (es lo que haría un servidor real).

### Verificación

- Suite: 924 pasan, 47 omitidas (antes: 884).
- Consola en vivo: 20 000 líneas en 1,5 s (≈13 000/s). En pausa: 20 000 líneas en 59 ms. Al reanudar: 772 ms para volcar 10 000 líneas. El plan pedía 2 000/s durante 10 s.
- Capturas 1280×720 (tema oscuro y claro) en `/tmp/wits0_shots/`: datos con colores, estado de pausa y reanudación.
- Caída del servidor (tests de integración con servidor simulado): las tramas de la caída quedan en la cola y en la grabación, salen en orden y sin repetidos al volver el servidor, y sobreviven a un reinicio de la aplicación.

### Pendiente

- Verificación en Windows (DPI 125/150, ventana maximizada, puerto serie real, reconexión con cable desconectado de verdad).
- Tema claro de la consola: los colores se validaron por contraste (≥ 4,5:1), no con equipo.
- Pulido del diálogo de fuente (hallazgo de la tarea 2).
