# Auditoría modular del cliente v4 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Revisar L1–L7 del cliente v4 (Transmisión, Auditoría, Servidor WMLS, Configuración, interfaz transversal, funciones y código mejorable), corregir cada hallazgo A o B con una prueba que falla antes, y cerrar cada lote con aprobación del responsable.

**Architecture:** Un proceso repetido por lote: observar el cliente ejecutado offscreen, registrar hallazgos con gravedad A/B/C, escribir pruebas en rojo, corregir en verde, correr la suite completa, capturar antes y después, registrar en Notion y esperar aprobación. Los lotes L2–L7 se detallan cuando empiezan, porque sus hallazgos aún no se han observado.

**Tech Stack:** Python 3.13, PySide6, pytest (con `QT_QPA_PLATFORM=offscreen`), pyflakes, Pillow para recortes de captura, Notion MCP para el registro.

**Spec:** `docs/superpowers/specs/2026-12-29-auditoria-modular-design.md`

## Global Constraints

- Sin llamadas reales al servidor WMLS; las pruebas de funciones usan servidores simulados fuera del repositorio.
- Credenciales solo de la cuenta de prueba; nunca en el repositorio ni en memoria.
- Sin commit ni push sin pedido explícito del responsable, lote por lote.
- Sección Sistema fuera de alcance (depende del trabajo de licencias).
- Capturas y scripts de observación en `/tmp/auditoria_modular/`, fuera del repositorio.
- Suite completa en verde al cerrar cada lote (976 pruebas en verde y 47 omitidas al inicio).
- Gravedad: A bloquea la tarea o puede dejar un dato incorrecto; B confunde o hace perder tiempo; C es cosmético.

## Review Focus

1. **Más de 60 canales en Transmisión:** la selección y el cambio de fuente no deben atorar la interfaz. Esperado: la tabla responde en menos de 100 ms por acción con 200 canales. Prueba: `tests/ui/test_large_tables.py::test_showing_toggling_and_live_frames_with_200_channels_are_fast`, ya existente; se confirma en L1 Task 1.
2. **Nombre de fuente muy largo:** el nombre no debe romper la lista ni tapar los botones. Esperado: se parte o se elide sin ocultar el tipo de conexión. Prueba nueva en L1 Task 3.
3. **Servidor caído durante una transmisión:** las tramas quedan en cola y se reenvían en orden. Esperado: nada se pierde ni se duplica. Pruebas existentes en `tests/unit/test_sqlite_spool.py` (`test_pending_keeps_order_does_not_mix_headers_and_respects_max`, `test_fail_counts_attempts_and_keeps_rows`); se revisa en L6 con el servidor simulado.
4. **Disco casi lleno:** la cola avisa según los niveles de alerta antes de llenar el disco. Esperado: aviso en el umbral configurado. Prueba existente en `tests/unit/test_queue_volume.py` (`test_levels_follow_share_of_available_space`); se revisa en L4 con la configuración.
5. **Fuente sin perfil de mapeo:** Transmisión debe explicar qué falta, no mostrar canales vacíos. Esperado: estado vacío con siguiente paso. Prueba nueva en L1 Task 4.

---

## Proceso por lote (se aplica a L1–L7)

Cada lote termina con el mismo cierre: suite completa, capturas antes y después, entrada de Notion y aprobación del responsable.

- [ ] **Paso 1: Observar.** Ejecutar el cliente offscreen y capturar cada pantalla del lote a 1280×720 y 1920×1080, oscuro y claro, con `/tmp/auditoria_modular/capturar_<lote>.py`.
- [ ] **Paso 2: Registrar hallazgos** en `/tmp/auditoria_modular/<lote>.md`, con ID (`L1-01`), gravedad, evidencia (captura) y corrección propuesta.
- [ ] **Paso 3: Escribir una prueba en rojo** por hallazgo A o B, en el archivo de prueba del módulo. Ejecutar y confirmar que falla por la causa correcta.
- [ ] **Paso 4: Corregir** lo mínimo para que la prueba pase. Ejecutar la prueba y confirmar que pasa.
- [ ] **Paso 5: Suite completa** con `QT_QPA_PLATFORM=offscreen python -m pytest -q`. Esperado: todo en verde, con el recuento anterior más las pruebas nuevas.
- [ ] **Paso 6: Lint** con `python -m pyflakes` sobre los archivos cambiados. Ignorar solo las importaciones de fixtures de pytest ya conocidas.
- [ ] **Paso 7: Capturas después** y revisión visual de cada una.
- [ ] **Paso 8: Entrada en Notion** con el formato de P-01 a P-15 (Resumen, Preguntas abiertas, Decisiones, Cambios, Historial).
- [ ] **Paso 9: Aprobación.** Esperar la confirmación del responsable antes de empezar el siguiente lote. El commit se hace solo si lo pide.

---

## Lote L1 · Transmisión

**Files (archivos que el lote puede tocar):**
- Modify: `features/transmission/presentation/transmission_panel.py`
- Modify: `features/transmission/presentation/target_picker.py`
- Modify: `features/transmission/presentation/destination_editor.py`
- Modify: `features/wits0_ingestion/presentation/sources_panel.py` (solo si el nombre largo se corta allí)
- Test: `tests/ui/test_transmission_panel.py`, `tests/ui/test_transmission_selection.py`, `tests/ui/test_large_tables.py`, `tests/ui/test_design_matrix.py`
- Create: `tests/ui/test_transmission_audit_l1.py` (pruebas de los hallazgos L1)

**Interfaces:**
- Consumes: `TransmissionPanel` (constructor `TransmissionPanel(controller, fixer=None)`), `_fill_channel_rows(cfg, profile)`, `_checked()`, `_channel_toggled(item)`, `_fill_destinations(cfg)`.
- Produces: los hallazgos L1 con su ID; las pruebas de L1 viven en `tests/ui/test_transmission_audit_l1.py`.

### Task 1: Línea base de rendimiento con 200 canales

- [ ] **Step 1: Confirmar la prueba existente.** Ejecutar `QT_QPA_PLATFORM=offscreen python -m pytest tests/ui/test_large_tables.py -q`. Esperado: pasa.
- [ ] **Step 2: Medir** cambiar la fuente activa y marcar un canal con 200 canales, y anotar los tiempos en `/tmp/auditoria_modular/L1.md`. Esperado: menos de 100 ms por acción.
- [ ] **Step 3: Cerrar la sospecha de los 60 canales.** Si la medición confirma que responde, registrar «L1-00: sin atasco con 200 canales» en el registro del lote y seguir. Si no, abrir hallazgo A y tratarlo como primera corrección.

### Task 2: Columna «Tendencia» sin datos

- [ ] **Step 1: Escribir la prueba en rojo** en `tests/ui/test_transmission_audit_l1.py`: con una fuente sin datos vivos, la columna «Tendencia» no debe ocupar más de un tercio del ancho de la tabla. Esperado en el rojo: falla con el ancho actual.
- [ ] **Step 2: Ejecutar** `python -m pytest tests/ui/test_transmission_audit_l1.py::test_trend_column_does_not_take_empty_space -q`. Esperado: FAIL.
- [ ] **Step 3: Corregir** el ancho de la columna en `transmission_panel.py` con `ui/tables.py` (anchos guardados) o con el ajuste de última columna ya usado en Mapeo.
- [ ] **Step 4: Ejecutar la prueba.** Esperado: PASS.

### Task 3: Nombre de fuente largo

- [ ] **Step 1: Escribir la prueba en rojo:** con el nombre «Equipo de respaldo con nombre largo de prueba», la lista de fuentes muestra el nombre completo en el tooltip y el tipo de conexión sigue visible en su propia línea. Esperado en el rojo: falla si el tipo se corta.
- [ ] **Step 2: Ejecutar** y confirmar FAIL.
- [ ] **Step 3: Corregir** la presentación del elemento de la lista (`ui/styles/lists.py` o el texto del elemento) sin cambiar el nombre guardado.
- [ ] **Step 4: Ejecutar** y confirmar PASS.

### Task 4: Fuente sin perfil de mapeo

- [ ] **Step 1: Escribir la prueba en rojo:** una fuente sin perfil muestra un estado vacío con el paso siguiente («Elige un perfil en Mapeo de canales») y no una tabla de canales vacía.
- [ ] **Step 2: Ejecutar** y confirmar FAIL.
- [ ] **Step 3: Corregir** con `ui/empty_state.py` en la zona de canales.
- [ ] **Step 4: Ejecutar** y confirmar PASS.

### Task 5: Cierre del lote L1

- [ ] **Step 1: Ejecutar Paso 1 a Paso 9** del proceso por lote.
- [ ] **Step 2: Registrar en Notion** como P-16 «Auditoría L1 · Transmisión».

---

## Lotes L2–L7 (ola móvil)

Los lotes siguientes se detallan cuando empiezan, con la misma estructura que L1 (observar, pruebas, correcciones). Cada uno deja su tabla de archivos y pruebas en el plan antes de empezar.

- **L2 Auditoría:** filtros con el combo de operación (corte a 1920), ruta temporal en el subtítulo, detalle, exportación y carga con muchas filas (`features/audit/presentation/`).
- **L3 Servidor WMLS:** barra superior, navegación, explorador, estados vacíos, borrado y servidor caído simulado (`features/witsml_transmission/presentation/witsml_panel.py`, `growing_dialogs.py`).
- **L4 Configuración:** largo de página, campos estirados, rutas temporales, tabla de servidores, cola y grabación (`features/settings/presentation/settings_panel.py`, `servers_group.py`).
- **L5 Interfaz transversal:** menús, barra de estado, diálogos, atajos y paleta (`ui/main_window.py`, `ui/commands.py`, `ui/command_palette.py`).
- **L6 Funciones:** flujos de punta a punta con servidores simulados (`features/wits0_ingestion/`, `features/transmission_queue/`).
- **L7 Código mejorable:** complejidad, duplicación y código muerto con herramientas estáticas; un plan por hallazgo, sin cambios masivos.

---

## Self-Review

1. **Cobertura del diseño:** L1–L7 tienen lote; el proceso por lote cubre observación, hallazgos, pruebas, corrección, capturas, Notion y aprobación; Sistema y Windows quedan fuera, como en el diseño. ✔
2. **Pasos:** cada paso de L1 tiene una acción y un resultado verificable. ✔
3. **Consistencia de nombres:** `TransmissionPanel`, `_fill_channel_rows`, `_checked`, `_channel_toggled`, `_fill_destinations` aparecen con la misma firma en el código actual. ✔
4. **Review Focus:** cada una de las cinco entradas tiene prueba existente o prueba nueva asignada a un lote o tarea. ✔
5. **Proporción:** el plan es más corto que el diseño más los detalles de L1; L2–L7 se dejan en ola móvil a propósito. ✔

**Plan complete and saved to `docs/superpowers/plans/2026-12-29-auditoria-modular.md`. Please review the plan. Which execution approach would you prefer?**

- **Subagent-driven:** un subagente nuevo implementa cada tarea y un revisor la valida antes de seguir. Más exhaustivo, pero cuesta más contexto y más tiempo.
- **Native:** yo implemento cada tarea en esta sesión y al final un revisor revisa la rama completa. Más rápido y barato; la revisión independiente llega solo al final.

**Recomiendo Native**, porque las tareas de L1 dependen de los mismos tres archivos y de la misma sesión de observación, y el costo de un error se limita a un lote que el responsable aprueba antes de seguir. ¿Confirmas el plan y el método?
