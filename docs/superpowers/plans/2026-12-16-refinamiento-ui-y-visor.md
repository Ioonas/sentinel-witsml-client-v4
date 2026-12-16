# Refinamiento de interfaz y visor de objetos — plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** íconos con tooltip en lugar de texto, un explorador más limpio y una pestaña «Vista» que dibuja logs, trayectorias y mudLogs del servidor.

**Architecture:**
- El dominio del visor (`features/object_viewer/domain/`) prepara datos puros: pistas, reducción de puntos, puntos de survey e intervalos. La presentación los dibuja con `QPainter`.
- Los íconos SVG de Lucide se tiñen con la paleta del tema desde `ui/icons.py`.
- El controlador WITSML lee los datos en segundo plano.

**Tech Stack:** Python 3.14, PySide6 (QtSvg incluido), pytest.

**Spec:** `docs/superpowers/specs/2026-12-16-refinamiento-ui-y-visor-design.md`

## Global Constraints
- Sin dependencias nuevas; los SVG de Lucide (ISC) van copiados en `assets/icons/` junto con su licencia.
- El visor lee como máximo 20 000 filas de log; si hay más, avisa y muestra el tramo final.
- «Seguir» refresca cada 10 s, solo para objetos que crecen.
- Por defecto se muestran las primeras 4 curvas no índice.
- Las acciones destructivas (Borrar, Borrar datos…, Descartar lote) conservan el texto.
- Todo botón de solo ícono lleva tooltip y nombre accesible con la forma «Acción · qué pasa después».
- Se conservan los nombres de los widgets que usan las pruebas.

## Review Focus
1. Log con valores nulos o no numéricos: la línea se corta, sin error. Prueba en Task 2.
2. Log de tiempo (índice ISO 8601): el eje se dibuja con fechas. Prueba en Task 2.
3. Trayectoria sin TVD/NS/EW en el servidor: se calcula con mínima curvatura. Prueba en Task 2.
4. MudLog sin litología: intervalo gris con la descripción. Prueba en Task 2.
5. Cambio de selección mientras se lee: el resultado tardío no pisa la vista nueva. Prueba en Task 4.

---

### Task 1: Íconos teñidos por tema
**Files:**
- Create: `ui/icons.py`
- Create: `assets/icons/*.svg`
- Create: `assets/icons/LICENSE-lucide.txt`
- Test: `tests/ui/test_icons.py`

**Interfaces:**
- Produces: `icon(name: str, color: str | None = None) -> QIcon`, teñido con el color del texto de la paleta activa. El caché se limpia con `clear_cache()`, que `apply_theme` llama.
- Produces: `icon_button(btn, name: str, tip: str) -> None`, que deja el botón con solo ícono, tooltip y accessibleName.

- [ ] Prueba: `icon("folder")` no es nulo y tiene un pixmap de 16 px. Un nombre inexistente lanza `KeyError` con el nombre. `icon_button` deja `text()==""`, `toolTip()==tip` y `accessibleName()` con la parte de `tip` anterior a « · ».
- [ ] Implementar. Para teñir, reemplazar `currentColor` en el SVG y renderizar con `QSvgRenderer`.
- [ ] Commit.

### Task 2: Dominio del visor
**Files:**
- Create: `features/object_viewer/domain/view_data.py`
- Test: `tests/unit/test_view_data.py`

**Interfaces:**
- Produces: `Track(mnemonic, unit, values: list[float|None], lo, hi)`
- Produces: `LogView(index_name, index_unit, time_index: bool, index: list[float], tracks: list[Track], truncated: bool)`
- Produces: `log_view(data: LogData, curves: Sequence[str] = (), max_rows=20000) -> LogView`. Por defecto usa las 4 primeras curvas no índice; los índices de tiempo se convierten a epoch en segundos.
- Produces: `decimate(index, values, pixels) -> list[(y, vmin, vmax)]`
- Produces: `survey_points(stations: list[Station], uom) -> (points, flagged)`, con el mismo formato que `SurveyPreview.set_points`.
- Produces: `Interval(top, base, lith: list[(type, pct)], description)`
- Produces: `mudlog_intervals(stations: list[Station]) -> list[Interval]`
- Produces: `lith_color(type) -> str` (hex)

- [ ] Pruebas:
  - nulos y textos no numéricos dan `None` y no cuentan en lo/hi;
  - índice de tiempo ISO convertido a epoch;
  - con 25 000 filas se queda con las 20 000 finales y `truncated=True`;
  - `decimate` devuelve ≤ pixels puntos;
  - survey sin TVD se calcula con mínima curvatura;
  - un intervalo sin litología da `lith==[]` y su color es gris;
  - «Sandstone» y «Shale» tienen colores distintos.
- [ ] Implementar. `geology_intervals` agrega `values["lithologies"]`, con el formato `tipo=pct;…` y el `;` escapado.
- [ ] Commit.

### Task 3: Vistas dibujadas
**Files:**
- Create: `features/object_viewer/presentation/views.py` (`LogTracksView`, `MudLogColumnView`)
- Create: `features/object_viewer/presentation/viewer.py` (`ObjectViewer(QWidget)`)
- Test: `tests/ui/test_object_viewer.py`

**Interfaces:**
- Produces: `ObjectViewer.show_log(LogView)`, `show_trajectory(points, flagged, uom)`, `show_mudlog(list[Interval])`, `show_message(text)`, `follow: QCheckBox`, `curves_btn` (menú de curvas) y la señal `curves_changed(list[str])`.
- `LogTracksView`:
  - rueda = zoom vertical alrededor del cursor;
  - arrastre = desplazamiento;
  - `zoom(factor)` y `visible_range()`;
  - tooltip con el índice y los valores bajo el cursor.

- [ ] Pruebas:
  - `show_log` deja las pistas pedidas;
  - `zoom(2)` reduce a la mitad el rango visible;
  - `show_mudlog` con un tooltip de intervalo que contiene el tipo y el porcentaje;
  - el mensaje vacío se ve si no hay datos.
- [ ] Implementar. La trayectoria reutiliza `SurveyPreview`.
- [ ] Commit.

### Task 4: Controlador y explorador
**Files:**
- Modify: `witsml_controller.py` (`load_view(item, curves=())`, señal `view_loaded(item, payload)`)
- Modify: `witsml_panel.py`
- Test: `tests/ui/test_server_explorer.py` (se amplía)

**Interfaces:**
- Consumes: Tasks 1–3.
- Explorador:
  - pestaña «Vista»;
  - `view_btn`;
  - doble clic sobre un objeto abre la Vista;
  - timer de 10 s para «Seguir»;
  - `tree_btn` (árbol oculto por defecto, recordado en `QSettings`);
  - conexión plegada (`conn_summary` y `change_conn_btn`);
  - una sola barra de íconos;
  - columnas Nombre, Tipo y Rango, con UID y Último cambio en el tooltip.

- [ ] Pruebas:
  - abrir la vista de un log pide `load_view` y la pestaña Vista queda activa;
  - un resultado tardío de otro objeto se ignora;
  - conectado: la fila de conexión está oculta y `conn_summary` es visible;
  - el árbol está oculto por defecto y `tree_btn` lo muestra;
  - la tabla tiene 3 columnas y el tooltip de la fila contiene el UID.
- [ ] Implementar y actualizar las pruebas existentes que leían 5 columnas.
- [ ] Commit.

### Task 5: Íconos y tooltips en toda la app
**Files:**
- Modify: paneles de Transmisión, Fuentes, Mapeo, Auditoría y Configuración; `main.py` (íconos de la navegación lateral).
- Test: `tests/ui/test_tooltips.py`

- [ ] Prueba: en cada página de la ventana principal, todo `QAbstractButton` visible sin texto tiene tooltip y accessibleName, y todo encabezado de tabla tiene tooltip.
- [ ] Implementar. Íconos para las acciones frecuentes; las destructivas conservan el texto.
- [ ] Commit.

### Task 6: Revisión de flujos, capturas y entrega
- [ ] Capturas de todas las páginas y del visor (oscuro, claro, BIGFONT) y revisión con `ui-review`. Se corrige lo que bloquee.
- [ ] Suite completa.
- [ ] Docs: `docs/visor-de-objetos.md` y actualización de `docs/explorador-servidor.md`.
- [ ] Página de Notion, push e informe.
