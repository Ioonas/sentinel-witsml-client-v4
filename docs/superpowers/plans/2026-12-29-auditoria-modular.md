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

## Lote L2 · Auditoría

**Observado (Paso 1–2):** capturas de Auditoría en oscuro y claro, 1280×720 y 1920×1080, vacía y con 40 operaciones; detalle de una operación con error; medición con 5000 filas.

| ID | Gravedad | Hallazgo | Corrección |
|---|---|---|---|
| L2-01 | B | El combo de operación cortaba «Todas las operaciones» (170 px) a 1280 y 1920: el mínimo de 12 caracteres lo angostaba. | `AdjustToContents`, sin mínimo en caracteres. |
| L2-02 | C | «well» se muestra en inglés en Objeto y en el encabezado del detalle. | Sin cambio: es el término WITSML estándar que el operador ya usa en el servidor. |
| L2-03 | C | La columna «Pozo / wellbore» ocupa 220 px fijos y sale vacía con datos de prueba. | Sin cambio: con datos reales se llena; el ancho es un valor guardado del operador. |
| L2-04 | — | Carga de 5000 filas: 238 ms; filtrar 23 ms; buscar 14 ms; limpiar 12 ms. Dentro de 100 ms por acción. | Sin cambio. Se fija una prueba de carga con límite de 1 s. |

**Archivos:** `features/audit/presentation/audit_panel.py`, `tests/ui/test_audit_l2.py` (nuevo).

**Pruebas:** `test_operation_combo_shows_its_full_first_label` (oscuro/claro × 1046 y 1686 px), `test_loading_5000_operations_stays_under_a_second`.

**Limpieza:** se quita el import sin uso `header_tips` de `audit_panel.py`.

---

## Lote L3 · Servidor WMLS

**Observado:** Servidor WMLS sin conexión y conectado a un servidor simulado (`FakeWmls`, sin red), en oscuro y claro, 1280×720 y 1920×1080; desconexión de la sesión.

| ID | Gravedad | Hallazgo | Corrección |
|---|---|---|---|
| L3-01 | B | Los nombres de objeto se recortaban al centro a 220 px aunque la columna Rango iba vacía: «Pozo de prue…con nombre…». | La columna Nombre llena el espacio que dejan Tipo y Rango; se quita el tope de 220 px al cargar. Corregido. |
| L3-02 | C | Con ventana de 1046 px el panel de contenido mide 297 px y el nombre completo no cabe. | Sin cambio: el recorte al centro con tooltip es el diseño original para nombres largos. |
| L3-03 | B | Con la sesión activa, un fallo deja el indicador en «Conectado» (verde) aunque el servidor no responda: el controlador no distingue un fallo de red de un error de negocio. | Decidido por el responsable (opción a): con sesión activa el indicador muestra «Sin respuesta» (estado `warn`, ámbar) y la sesión se mantiene; vuelve a «Conectado» con la siguiente operación que responda. Corregido. |
| L3-04 | — | Desconexión: el estado vuelve a «Sin conexión» con los estados vacíos y su botón; la URL y el usuario se conservan. | Sin cambio. |
| L3-05 | B | Los avisos de borrado no decían en qué servidor se aplicaba el cambio. | Los tres avisos (objeto, datos de log, estaciones/intervalos) incluyen el servidor, además del aviso de que no se puede deshacer y de que Cancelar es la opción por omisión. Corregido. |

**Archivos:** `features/witsml_transmission/presentation/witsml_panel.py`, `features/witsml_transmission/presentation/growing_dialogs.py`, `ui/styles/theme.py`, `tests/ui/test_witsml_l3.py` (nuevo), `tests/ui/test_witsml_panel.py` (pruebas añadidas).

**Pruebas:** `test_long_object_name_is_readable_in_the_contents_list` (oscuro y claro, 1046 y 1686 px). Verificadas en rojo: la columna medía 220 px con un texto de 319 px.

**Pruebas añadidas:** `test_failure_while_connected_keeps_the_session_and_says_no_answer` y `test_badge_returns_to_connected_after_a_later_success` (L3-03); `test_delete_warning_names_the_server_and_the_object` y `test_dialog_warnings_name_the_server` (L3-05).

**Revisión:** cambios pequeños y localizados; se verificó con pruebas antes y después. No se lanzó un revisor independiente: el cambio no justifica un segundo agente. Capturas de cierre (ventana completa con FakeWmls, oscuro y claro, 1280×720 y 1920×1080; estado «Sin respuesta»; diálogos de borrado): la insignia muestra «Sin respuesta» con la sesión activa y el aviso de borrado nombra el servidor. Hallazgo abierto L3-06 (B, pendiente de decisión): la barra inferior muestra «WMLS Error» tras un fallo y no vuelve a «Conectado» aunque el panel sí, porque `main.py` solo limpia el error al conectar o desconectar; corregirlo pide una señal de éxito de las operaciones y se deja para L5.

---

## Lote L4 · Configuración

**Observado:** página Configuración con servidor simulado (`FakeWmls`), oscuro y claro, 1280×720 y 1920×1080; HOME temporal, sin red.

| ID | Gravedad | Hallazgo | Corrección |
|---|---|---|---|
| L4-01 | B | «Guardar» y los mensajes de error (p. ej. «La URL debe usar HTTPS») estaban al final de la página con desplazamiento: a 1280×720 no se ven, y el error queda lejos del campo. | La barra con mensajes y «Guardar» pasa a una franja fija bajo el área con desplazamiento. Corregido. |
| L4-02 | C | La tabla «Servidores de destino» vacía no dice qué hacer; sin siguiente paso. | Una línea sobre la tabla dice el siguiente paso (Agregar… y después elegirlo en Transmisión); se oculta al haber servidores. Corregido; texto elegido por el agente, pendiente de aprobación del responsable. |
| L4-03 | C | Los campos numéricos ocupan todo el ancho (hasta 1870 px a 1920): «60 s» o «3 s» quedan lejos de su etiqueta en pantallas grandes. | Sin cambio: la alineación de etiquetas ya se probó en la auditoría de UI; el ancho lo decide el operador. |
| L4-04 | — | Las columnas de etiquetas, las notas bajo cada grupo y los grupos con su título se ven consistentes en oscuro y claro. | Sin cambio. |

**No revisado en este lote:** los botones solo con ícono de la tabla «Servidores de destino» (llave, lápiz) y sus avisos; esa tabla vive fuera de `settings_panel.py`. Queda para la revisión de L5 (interfaz transversal).

**Archivos:** `features/settings/presentation/settings_panel.py`, `features/settings/presentation/servers_group.py`, `tests/ui/test_settings_panel.py` (pruebas añadidas).

**Pruebas:** `test_save_button_and_errors_stay_visible_at_720_high`. Verificada en rojo sobre la aserción correcta (la barra estaba dentro del área con desplazamiento) y en verde tras el cambio.

---

## Lote L5 · Interfaz transversal

**Observado:** barra de estado, paleta de comandos y diálogos (servidor, borrado), oscuro y claro, con servidor simulado; HOME temporal, sin red.

| ID | Gravedad | Hallazgo | Corrección |
|---|---|---|---|
| L3-06 | B | La barra inferior mostraba «WMLS Error» tras un fallo y no volvía a «Conectado» tras una operación exitosa: `main.py` solo limpiaba el error al conectar o desconectar. | Una operación que responde (guardar, borrar, cargar hijos, detalles, carpetas, vista) limpia el error en la barra. Corregido. Prueba: `test_status_bar_leaves_error_after_a_successful_operation`, en rojo sobre el texto «Error». |
| L5-01 | B | La paleta de comandos mostraba el atajo solo en un tooltip: quien la usa para aprender no lo ve. | El atajo va en cada fila («Ir a Servidor WMLS · Ctrl+5»). Corregido. Prueba: `test_palette_shows_the_shortcut_on_the_row_not_only_in_a_tooltip`, en rojo. |
| L5-02 | B | Una casilla marcada solo cambiaba de color, sin marca: el estado dependía solo del color. | La casilla marcada muestra la marca `check.svg` con el color del tema, además del relleno. Corregido. Prueba: `test_checked_checkbox_shows_a_check_mark_not_only_a_fill`, en rojo. |
| L5-03 | B | Una opción de radio marcada (p. ej. «Usar la conexión del panel Servidor WMLS») solo cambiaba de color, sin punto: mismo problema que L5-02. | El punto de la opción marcada viene de `assets/icons/dot.svg` con el color del tema. Corregido. Prueba: `test_checked_radio_shows_a_dot_not_only_a_fill`, en rojo. |
| L5-04 | — | La barra de estado tras una recuperación muestra «WMLS Sin conexión» cuando no hay sesión: es el estado correcto. | Sin cambio. |
| L5-05 | — | Diálogos de servidor, fuente, contraseña, destino y unidad: los errores se muestran junto a la acción y «Guardar» queda deshabilitado mientras falten datos. | Sin cambio. |

**Revisado en L5:** diálogos de servidor, fuente, contraseña, destino y unidad (oscuro y claro), y confirmaciones de borrado (L3). Menús y atajos: Ctrl+1..6 y comandos ya probados en L1 y P-11. **No revisado:** `DestinationEditor` y `TargetPicker` (diálogos de destino en Transmisión), que dependen de servidores y perfiles reales; quedan para la verificación en Windows.

**Archivos:** `main.py`, `ui/command_palette.py`, `ui/styles/arrows.py`, `ui/styles/theme.py`, `assets/icons/dot.svg` (nuevo), `tests/ui/test_status_l5.py` (nuevo), `tests/ui/test_commands.py`, `tests/ui/test_visual_audit.py` (pruebas añadidas).

---

## Lote L6 · Funciones de punta a punta

**Observado:** flujos con servidor simulado (`FakeWmls`, sin red): recepción por TCP, UDP y serie (transportes con sockets y puerto serie falso), canalización al log, reintento tras caída del servidor (`test_outage_recovery`), y exportación de la grabación (`test_recording`).

| ID | Gravedad | Hallazgo | Corrección |
|---|---|---|---|
| L6-01 | B | No había un flujo extremo UDP → canalización → log con sockets reales; UDP solo se probaba al nivel del transporte. | Nueva prueba `test_udp_frames_reach_the_log_through_the_simulated_server`: 20 tramas por UDP llegan al log y se cuentan como enviadas. Pasa (cobertura, sin error previo). |
| L6-02 | — | Recepción TCP de extremo a extremo: cubierta por `test_live_wits0` (requiere DataStore real, se omite sin credenciales) y por pruebas de transporte. | Sin cambio: no se agrega una prueba live nueva. |
| L6-03 | — | Reintento con el servidor caído y reenvío al volver: cubierto por `test_outage_recovery` (con cola en disco). | Sin cambio. |
| L6-04 | — | Exportación de la grabación: cubierta por `test_recording` y `test_recording_events`. | Sin cambio. |

**Archivos:** `tests/integration/test_sim_udp_flow.py` (nuevo).

---

## Lote L7 · Código mejorable (hallazgos, sin cambios masivos)

**Herramientas:** `radon cc -s -n E` (complejidad ciclomática) y `vulture --min-confidence 60` (código sin uso). Se revisó cada candidato con `grep` dentro y fuera de `tests/` antes de registrarlo.

**Complejidad (rango E o F):**

| ID | Gravedad | Hallazgo | Corrección propuesta |
|---|---|---|---|
| L7-01 | B | `features/error_fixes/domain/diagnose.py` `diagnose` (F, 62) y `apply_fix` (F, 45) concentran todas las reglas de diagnóstico y corrección en una función. Cambiar una regla obliga a releer todo. | Separar en una función por regla (tabla de reglas). Cambio grande: requiere decisión antes de tocarlo. |
| L7-02 | B | `transmission_panel.py` `_fill_destination_rows` (M, 55) y `_show` (M, 35). | Extraer el armado de cada fila y de cada grupo de controles. Cambio mediano, con pruebas de UI existentes como red. |
| L7-03 | C | `channel_mapping/domain/mapping.py` `MappingProfile.errors` (E, 34) y `profile_io.py` `legacy_profile` (E, 31). | Sin acción inmediata: son validaciones de un solo propósito; dividir solo si aumentan. |

**Código sin uso (vulture):**

| ID | Gravedad | Hallazgo | Verificación | Corrección propuesta |
|---|---|---|---|---|
| L7-04 | C | `channel_mapping/domain/mapping.py` `migrate_profile`: no se llama desde ningún lugar, ni en `tests/`. | `grep` sin resultados fuera de su definición. | Eliminar cuando se confirme que no es API para un perfil viejo. |
| L7-05 | C | `channel_mapping/domain/catalog.py` `WITS0_TIME_CODES`: constante sin uso. Su comentario habla del cliente anterior. | Solo aparece en su definición. | Eliminar o documentar como referencia. |
| L7-06 | C | `audit/presentation/detail_dialog.py` atributo `last_fix`: se asigna y nunca se lee. | Un solo uso (asignación). | Eliminar. |
| L7-07 | B | `error_fixes/domain/diagnose.py` campo `Fix.needs_server`: el comentario dice «la ejecuta la aplicación con confirmación», pero ningún código lo lee. | `grep` muestra solo la definición y las asignaciones `needs_server=True`. La seguridad real viene de que `apply_fix` «no envía nada» (ver su docstring), no del campo. | Eliminar el campo o usarlo de verdad. Corregir el comentario en cualquier caso. Requiere decisión: si la app debe pedir confirmación para estas correcciones, es un cambio de flujo. |

**Falsos positivos descartados:** los métodos de eventos de Qt (`mousePressEvent`, `wheelEvent`, `createEditor`, `setEditorData`, `setModelData`) los llama Qt por nombre. `facts_text`, `issues_text`, `text_at` y `subset` sí se usan (en `tests/` o en la app), y vulture no lo detecta por eso.

**Decisiones tomadas (2026-12-30):**
- L7-07: se elimina el campo `Fix.needs_server` y se quita de sus tres usos. Sin cambio de flujo: nada lo leía.
- L7-04, L7-05, L7-06: borrados (`migrate_profile`, `WITS0_TIME_CODES`, `last_fix`). Suite en verde.
- L7-01 y L7-02: quedan para un lote aparte, con pruebas de cada regla como red antes de refactorizar.
- L6-02: sin simulación TCP; el transporte ya tiene pruebas unitarias y la prueba live cubre el resto en Windows.

---

## Lote L8 · Refactor de diagnóstico (L7-01 y L7-02 de la ola de código)

**Decisión tomada:** el refactor de `diagnose` y `apply_fix` va en lote aparte (2026-12-30).

**Red antes de tocar el código:** `tests/unit/test_error_fixes_golden.py` congela la salida de `diagnose` y `apply_fix` para 21 casos que cubren cada rama. Se generó desde el código anterior y se verificó que pasa antes del refactor (commit `3c3c496`).

| ID | Gravedad | Hallazgo | Corrección |
|---|---|---|---|
| L8-01 | B | `diagnose` (F, 62) y `apply_fix` (F, 45) hacían todo en una función. | Refactor sin cambio de salida: una función por regla de diagnóstico (`_check_order`, `_check_units`, `_check_unitlist`, …) y una por corrección (`_apply_rows`, `_apply_split`, `_apply_swap`, …). El golden pasa sin cambios. |
| L8-02 | B | El aviso de -432 («borra primero los dependientes») se perdía si el contexto no traía XML; un borrado no trae XML, así que el consejo nunca aparecía en borrados. | Prueba roja `test_dependents_advice_is_shown_even_without_xml` (confirmada en rojo), luego corrección: `_check_dependents` también corre en la rama sin XML. Único caso del golden que cambia: `borrado_con_dependientes`, regenerado a propósito. |

**Archivos:** `features/error_fixes/domain/diagnose.py`, `tests/unit/test_error_fixes.py` (+1 prueba), `tests/unit/test_error_fixes_golden.py` (nuevo), `tests/unit/fixtures/error_fixes_golden.json` (nuevo).

**Pendiente de L7-02 (`_fill_destination_rows` y `_show` en Transmisión):** no entra en L8; queda como lote aparte con sus pruebas de UI como red.

---

## Lote L9 · Refactor de Transmisión (L7-02)

**Red antes de tocar el código:** `tests/ui/test_destination_table_golden.py` congela texto, tooltip, color y estado de cada celda de la tabla de destinos y el resumen de la tarjeta, para cuatro escenarios (un destino parado, dos parados, dos corriendo, uno incompleto). Se generó desde el código anterior (commit `55106d5`).

| ID | Gravedad | Hallazgo | Corrección |
|---|---|---|---|
| L9-01 | B | `TransmissionPanel._fill_destination_rows` (F, 55): una función armaba estado, celdas, tooltips, color y resumen. | Partida en `_destination_row` (datos de la fila en `_DestRow`), `_destination_tips`, `_write_destination_row` y `_fill_destination_card`. Golden sin cambios. |
| L9-02 | B | `TransmissionPanel._show` (E, 35): visibilidad, botones, tarjetas, perfil y pestaña en una sola función. | Partida en `_set_visibility`, `_fill_run_controls`, `_fill_source_card`, `_fill_mapping_card`, `_enable_content` y `_reset_tab_on_arrival`, con el mismo orden de efectos. Las pruebas de panel y de destinos pasan. |

**Verificación:** `radon cc -n D` ya no marca nada en el panel; pyflakes sin errores nuevos; 49 pruebas de UI de Transmisión y destinos en verde.

**Límite de la red:** el golden no cubre el estado «auth» (contraseña rechazada) de la tabla; lo cubren `test_destinations_ui` y `test_rejected_credentials_are_audited_once_and_the_recovery_too`.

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
