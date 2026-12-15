# Cola persistente con gzip y compresión de Auditoría — plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** las filas de cada destino viven en una cola SQLite con segmentos gzip. Salen en orden y sin duplicados, tienen cuarentena y alertas de volumen contra el disco. La Auditoría se comprime por antigüedad.

**Architecture:**
- Feature nueva `features/transmission_queue/`, con:
  - `domain/volume.py`: niveles de alerta, puro;
  - `adapters/sqlite_spool.py`: `SpoolStore`;
  - `application/spool_buffer.py`: `SpoolBuffer`, con la misma interfaz que `RowBatcher`, más `ack`.
- `LogFeeder` recibe el buffer por inyección y `DestinationSender` gana `persist()`, `set_aside()` y `discard_next()`.
- El controlador WITS0 crea un buffer por destino, mide el volumen cada 10 s y registra los cambios de nivel en Auditoría.
- La compresión de Auditoría va en `features/audit/adapters/archive.py`.

**Tech Stack:** Python 3.14 (`sqlite3`, `gzip`, `shutil`), PySide6, pytest.

**Spec:** `docs/superpowers/specs/2026-12-15-cola-persistente-design.md`

## Global Constraints

- Sin dependencias nuevas.
- SQLite con `journal_mode=WAL` y `synchronous=NORMAL`; payload = gzip de CSV (una fila por línea, índice primero, texto tal cual).
- Un segmento por turno de 1 s y destino. Un segmento se borra solo tras una respuesta correcta del servidor.
- Lotes de envío ≤ `maxDataNodes` y ≤ `maxDataPoints` / ancho, según el GetCap del destino.
- Niveles por defecto: aviso 50 %, alto 75 %, crítico 90 %; reserva de 2 GB. Porcentaje = cola / (cola + libre).
- Con la reserva alcanzada no se aceptan filas nuevas: se conserva lo viejo y se cuentan las rechazadas.
- Auditoría: se comprime a los 7 días (rango 1–365), en archivos `audit-AAAA-MM.jsonl.gz` y `audit-xml-AAAA-MM.jsonl.gz`, que nunca se borran solos.
- Las fuentes solo en monitoreo no usan cola. Textos en español.

## Review Focus

- La app se cierra con un segmento a medio escribir: al reabrir, la cola se lee sin error y no hay filas repetidas (test en la Tarea 2).
- El servidor ya guardó un lote pero la respuesta se perdió: al reconectar no se duplica nada, porque `resume_after` limpia la cola (Tarea 3).
- El perfil cambia de curvas con datos en cola: lo viejo se envía con sus curvas originales, sin mezclar (Tarea 3).
- El disco se llena mientras el destino está caído: se deja de aceptar, se cuenta y se avisa una sola vez por cambio de nivel (Tarea 4).
- Una línea de Auditoría corrupta o un `.gz` truncado no impiden comprimir ni leer el historial (Tarea 5).

---

### Tarea 1: Niveles de volumen y ajustes

**Files:** crear `features/transmission_queue/domain/volume.py`; modificar `shared/config_store.py`; tests `tests/unit/test_queue_volume.py`.

**Interfaces:**
- **Produce:**
  - `QueueLimits(warn_pct=50, high_pct=75, critical_pct=90, reserve_bytes=2*1024**3)`.
  - `VolumeReport(level: str, percent: float, queue_bytes: int, free_bytes: int, accepting: bool)`, donde `level` vale `"normal" | "aviso" | "alto" | "critico"`.
  - `assess(queue_bytes, free_bytes, limits) -> VolumeReport` y `describe(report) -> str`.
- **Produce:** campos de `Settings`:
  - `queue_dir: str = ""`, `queue_warn_pct: int = 50`, `queue_high_pct: int = 75`, `queue_critical_pct: int = 90`, `queue_reserve_gb: float = 2.0`;
  - `audit_compress_days: int = 7`, `audit_include_archive: bool = False`.

- [ ] **Tests:**
  - `assess(100, 900, L)` → normal, 10 %.
  - `assess(600, 400, L)` → aviso; 800/200 → alto; 950/50 → critico.
  - Con `free_bytes < reserve_bytes` → `accepting is False` y level critico.
  - `describe` da `"Cola: 120 MB · 2 % del espacio disponible (5.8 GB libres)"` para 120 MiB y 5.8 GiB.
  - Los ajustes validan que warn < high < critical ≤ 99, que la reserva esté entre 0.1 y 100 y que los días estén entre 1 y 365.
- [ ] Fallar, implementar, pasar y hacer commit.

### Tarea 2: SpoolStore (SQLite + gzip)

**Files:** crear `features/transmission_queue/adapters/sqlite_spool.py`; test `tests/unit/test_sqlite_spool.py`.

**Interfaces:**
- **Produce:**
  - `SegmentHeader(well, wellbore, log, mnemonics: tuple, units: tuple)`.
  - `Segment(id, dest_key, header, rows: List[List[str]], first_index, last_index, attempts, state, last_error)`.
- **Produce:** `SpoolStore(path)`, seguro entre hilos (un `threading.Lock`, `check_same_thread=False`), con:
  - `append(dest_key, header, rows) -> int` (ignora listas vacías y devuelve 0);
  - `pending(dest_key, max_rows: int) -> List[Segment]`: consecutivos con la misma cabecera, desde el más viejo, hasta juntar `max_rows`; siempre al menos 1;
  - `delete(ids)`, `fail(ids, error)` (suma `attempts`), `quarantine(ids, error)`;
  - `replace_rows(seg_id, rows)`: reescribe y, si queda vacío, borra;
  - `summary(dest_key) -> QueueSummary(rows, segments, bytes, oldest: Optional[str], quarantined_rows)`;
  - `discard(dest_key) -> int`;
  - `size_bytes() -> int`: db + wal + shm;
  - `vacuum_if_empty() -> bool`;
  - `close()`.

- [ ] **Tests:**
  - `append` y `pending` devuelven las filas tal cual (texto del índice idéntico, como `"2026-12-15T10:00:00.500Z"`).
  - El payload guardado empieza con la firma gzip `\x1f\x8b`.
  - `pending` no mezcla cabeceras distintas y respeta el orden.
  - `delete` de lo enviado deja lo demás.
  - Las filas en cuarentena no salen en `pending` y sí cuentan en `summary.quarantined_rows`.
  - Al reabrir el archivo con otro `SpoolStore` sigue todo.
  - Un BLOB corrupto se pasa a cuarentena con el error «segmento ilegible» y no rompe `pending`.
  - `vacuum_if_empty` reduce el tamaño tras borrar todo.
  - Dos hilos agregan 500 segmentos cada uno sin errores.
- [ ] Fallar, implementar, pasar y hacer commit.

### Tarea 3: SpoolBuffer en el feeder y en el emisor

**Files:**
- crear `features/transmission_queue/application/spool_buffer.py`;
- modificar `features/channel_mapping/domain/mapping.py` (`RowBatcher.ack` no-op, `RowBatcher.taken_header = None`), `features/channel_mapping/application/feeder.py` y `features/wits0_ingestion/application/fanout.py`;
- test `tests/unit/test_spool_buffer.py`.

**Interfaces:**
- **Consume:** `SpoolStore` y `SegmentHeader`.
- **Produce:** `SpoolBuffer(store, dest_key, header_fn: Callable[[], SegmentHeader], time_index: bool)`, con la interfaz de `RowBatcher`:
  - `pending`, `add`, `take`, `requeue`, `resume_after`;
  - `commit() -> int`: guarda el segmento abierto;
  - `ack()`: borra lo tomado;
  - `taken_header: Optional[SegmentHeader]`;
  - `accepting: bool` y `refused: int`;
  - `set_aside(error) -> int` y `discard_next() -> int`: sobre el próximo lote.
- **Produce:** `LogFeeder(..., buffer=None)`. Si llega, reemplaza a `RowBatcher`. Además:
  - `send_batch` arma el XML con `taken_header` cuando existe y llama a `ack()` tras una respuesta correcta;
  - se quita `MAX_PENDING_ROWS` cuando hay buffer.
- **Produce:** `DestinationSender.persist()`, que vacía la bandeja y llama a `commit()`. También `set_aside()` y `discard_next()`, que vuelven a READY. `snapshot()` agrega `queued_rows`, `queued_bytes`, `oldest`, `quarantined` y `refused`.

- [ ] **Tests:**
  - Con `FakeWmls` sin red (lanza `ConnectError`), 30 tramas → `persist()` → al recrear el feeder con un `SpoolStore` nuevo sobre el mismo archivo, `pending == 30`.
  - Restaurada la red, `send_once` envía las 30 en orden y la cola queda vacía.
  - Un rechazo −1056 deja los datos en cola y el estado DATA_ERROR; `set_aside()` los pasa a cuarentena y el siguiente `send_once` envía lo posterior.
  - `discard_next()` borra el lote y devuelve las filas.
  - `resume_after("105")` con filas 100–110 en cola deja 106–110.
  - Al cambiar el perfil con datos en cola, el XML del primer lote usa las curvas viejas y el segundo las nuevas.
  - `accepting=False` hace que `add` devuelva False, sume `refused` y no guarde.
- [ ] Fallar, implementar, pasar y hacer commit.

### Tarea 4: Controlador, alertas e interfaz de la cola

**Files:**
- modificar `features/wits0_ingestion/presentation/controller.py`, `sources_panel.py` y `features/settings/presentation/settings_panel.py`;
- modificar `features/audit/presentation/labels.py` (operaciones `QueueLevel`), `ui/main_window.py` (barra de estado) y `main.py`;
- tests `tests/ui/test_queue_ui.py`.

**Interfaces:**
- **Consume:** las Tareas 1–3.
- **Produce:**
  - `Wits0Controller(..., spool: Optional[SpoolStore] = None)` con:
    - `queue_report() -> VolumeReport`;
    - `check_volume(now=None)`, que en cada cambio de nivel escribe en Auditoría `AuditEntry(operation="QueueLevel", object_type="cola", detail=describe(r), code=1 si normal, -1 si no)` y emite la señal `volume(object)`;
    - `set_aside(source, dest)` y `discard_next(source, dest)`;
    - `queued(source) -> int` y `discard_queue(source, dest=None) -> int`.
  - La señal se mide cada 10 s desde `pump_all`, con un reloj inyectable.
- **Interfaz:**
  - En la tabla de destinos, columna «En cola» («1 234 filas · 2.1 MB · desde 10:41») y «En cuarentena» en el tooltip.
  - En DATA_ERROR, los botones «Apartar y continuar» y «Descartar lote…» (este con confirmación).
  - Al borrar una fuente o un destino con datos en cola, una confirmación que dice cuántas filas se descartarán.
  - En la barra de estado, la etiqueta `describe()` con el color del nivel.
  - En Configuración, el grupo «Cola de transmisión» con carpeta, aviso, alto, crítico y reserva.
  - En Auditoría, los textos «Cola en aviso», «Cola alta», «Cola crítica» y «Cola normal».
  - Al cerrar con datos en cola, el diálogo de cierre dice «N filas quedan en cola y se enviarán al volver a abrir».
- [ ] **Tests:**
  - Un reloj falso y una función de disco falsa llevan la cola de normal a aviso y de vuelta. Eso deja 2 entradas en Auditoría, no una por cada medición.
  - Con la reserva alcanzada, los buffers pasan a `accepting=False`.
  - La columna «En cola» muestra filas y MB.
  - «Apartar y continuar» aparece solo en DATA_ERROR.
  - Borrar un destino con datos pregunta antes.
  - Configuración guarda y valida los niveles.
- [ ] Fallar, implementar y pasar. Hacer capturas en oscuro, claro y letra grande, revisarlas con criterio de ui-review y corregir. Commit.

### Tarea 5: Compresión de Auditoría

**Files:**
- crear `features/audit/adapters/archive.py`;
- modificar `audit_log.py`, `audit_xml_store.py`, `audit_panel.py`, `settings_panel.py` y `main.py`;
- test `tests/unit/test_audit_archive.py` y una parte en `tests/ui/test_audit_detail.py`.

**Interfaces:**
- **Produce:**
  - `compress_older_than(path: Path, days: int, now: datetime, prefix: str) -> int`. Recorre el archivo y sus rotados, mueve a `prefix-AAAA-MM.jsonl.gz` (agrega un miembro gzip si ya existe) lo que es más viejo que `now - days`, deja el resto y devuelve cuántas líneas movió.
  - `read_archives(dir: Path, prefix: str) -> Iterator[dict]`, que tolera un gzip truncado: lee lo que puede y lo registra.
- **Produce:** `AuditLog.archived() -> List[AuditEntry]` y `AuditXmlStore.get` busca también en los `.gz`.
- En el panel, la casilla «Incluir historial comprimido». En `main.py` se comprime al abrir y cada 24 h con un QTimer.
- [ ] **Tests:**
  - Con líneas de hace 10 y 2 días y `days=7`, las de 10 días quedan en el `.gz` del mes y las de 2 días en `audit.jsonl`.
  - Repetirlo no duplica.
  - Una línea corrupta se queda en el archivo vivo.
  - `AuditXmlStore.get` encuentra un id archivado.
  - El panel con la casilla muestra las entradas archivadas.
  - Un `.gz` truncado no rompe la lectura.
- [ ] Fallar, implementar, pasar y hacer commit.

### Tarea 6: En vivo, documentación, Notion y push

- [ ] En `tests/integration/test_live_queue.py`, contra el DataStore con objetos SWC-TEST:
  1. con el puerto en «red caída», encolar 60 filas en 3 turnos;
  2. cerrar y reabrir el `SpoolStore`;
  3. con la red de vuelta, vaciar la cola y comprobar con GetFromStore que hay exactamente 60 filas en orden;
  4. pre-cargar en el servidor las filas 1–20 y comprobar que al vaciar no se duplican;
  5. forzar un −1056, apartarlo y comprobar que lo posterior sí llega;
  6. limpiar.
- [ ] Ejecutar la suite completa con XSD y comprobar que no quedan restos SWC-TEST.
- [ ] Documentar en `docs/cola-de-transmision.md` y `docs/auditoria.md`, crear la página de Notion, hacer push y reportar.
