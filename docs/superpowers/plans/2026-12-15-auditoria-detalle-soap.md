# Detalle SOAP en Auditoría — plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** abrir cada operación de Auditoría y ver su ficha. Los errores muestran además el XML enviado y la respuesta del servidor.

**Architecture:**
- El adaptador httpx adjunta a cada respuesta, y a cada `WmlsHttpError`, un `CallInfo` con la correlación, el HTTP, los tamaños y el cuerpo.
- `AuditingWmlsPort` amplía `AuditEntry` con los datos de identificación. Solo en los errores, escribe el XML en `AuditXmlStore` (`audit-xml.jsonl`).
- El panel agrega la columna Correlación y el diálogo `AuditDetailDialog`.

**Tech Stack:** Python 3.14, PySide6, httpx, lxml, pytest.

**Spec:** `docs/superpowers/specs/2026-12-15-auditoria-detalle-soap-design.md`

## Global Constraints

- XML completo solo si `code <= 0` o hubo excepción. Las correctas no guardan XML.
- No se guardan valores de curvas en `AuditEntry`, ni cabeceras HTTP o credenciales en ningún archivo.
- `audit-xml.jsonl` rota a 20 MB y conserva 5 archivos.
- Las entradas viejas de `audit.jsonl`, sin campos nuevos, se leen con valores vacíos.
- Vista: si hay más de 40 filas `<data>`, se muestran las primeras y últimas 20 y se avisa cuántas se omitieron. Guardar escribe el XML completo.
- Textos de la interfaz en español; los commits describen el cambio y terminan con las líneas de coautoría.

## Review Focus

- Una entrada vieja de `audit.jsonl` debe leerse sin error (test en la Tarea 2).
- Un HTTP 500 con un cuerpo HTML que no es SOAP debe guardar ese cuerpo como respuesta (Tarea 3).
- Un error de red debe guardar lo enviado, y la respuesta debe decir cuál fue el error (Tarea 3).
- Un XML de error ya rotado debe mostrar la nota «ya no está disponible» (Tarea 4).
- Un XML no legible en el resumen no debe romper el registro (test existente; se amplía en la Tarea 2).

---

### Tarea 1: CallInfo en el adaptador

**Files:** modificar `features/witsml_transmission/domain/models.py` y `adapters/httpx_wmls_client.py`; test `tests/unit/test_httpx_call_info.py`.

**Interfaces:**
- **Produce:** `@dataclass(frozen=True) CallInfo(correlation_id: str = "", http_status: int = 0, bytes_out: int = 0, bytes_in: int = 0, body: str = "")`.
- **Produce:** `WmlsResponse.call: Optional[CallInfo] = field(default=None, compare=False)`.
- **Produce:** `WmlsHttpError.call: Optional[CallInfo]`.

- [ ] **Test** con `httpx.MockTransport`. Una respuesta SOAP con la cabecera `x-correlation-id: abc` da `resp.call.correlation_id == "abc"`, `http_status == 200`, `bytes_out == len(sobre)` y `bytes_in == len(cuerpo)`. Un 401 lanza un `WmlsHttpError` con `exc.call.http_status == 401`. Un 500 con HTML da `exc.call.body` que empieza por `<html`.
- [ ] Verificar que falla, implementar (`dataclasses.replace(parse_response(...), call=info)`) y verificar que pasa.
- [ ] Commit.

### Tarea 2: Entrada ampliada y resumen

**Files:** modificar `features/audit/domain/entry.py`; test `tests/unit/test_audit.py`.

**Interfaces:**
- **Produce:** `AuditEntry`, con todos los campos nuevos con valor por defecto, en este orden: `id: str = ""`, `correlation_id: str = ""`, `http_status: int = 0`, `options_in: str = ""`, `bytes_out: int = 0`, `bytes_in: int = 0`, `name: str = ""`, `index_range: str = ""`, `curves: str = ""`.
  - `index_range` usa el formato `"inicio → fin"`.
  - `curves` lleva los mnemónicos separados por coma.
- **Produce:** `XmlSummary` gana `name`, `index_range` y `curves`.
- **Produce:** `trim_data_rows(xml: str, keep: int = 20) -> tuple[str, int]`, que devuelve el texto y cuántas filas omitió.

- [ ] **Tests:**
  - Log con 3 filas `<data>` → `index_range == "1000.5 → 1002.5"` y `curves == "DEPT,ROPA"` (sacado de `mnemonicList`).
  - Trayectoria → rango de md.
  - mudLog → del primer `mdTop` al último `mdBottom`.
  - `name` sale del elemento `<name>` del objeto.
  - Una línea JSON vieja, sin campos nuevos, se lee.
  - Con 100 filas, `trim_data_rows` deja 40 y devuelve 60 omitidas; con 30 filas no toca nada.
- [ ] Fallar, implementar, pasar y hacer commit.

### Tarea 3: Guardar el XML de los errores

**Files:**
- crear `features/audit/adapters/audit_xml_store.py`;
- modificar `features/audit/adapters/auditing_port.py`, `audit_log.py` (sacar `_rotate` a una función compartida) y `main.py`;
- test `tests/unit/test_audit_xml.py`.

**Interfaces:**
- **Produce:** `AuditXmlStore(path: Path, *, max_bytes=20*1024*1024, keep=5)` con:
  - `put(entry_id, *, xml_in, options_in, response, error)`;
  - `get(entry_id) -> Optional[dict]`, que busca en el archivo actual y en los rotados.
- **Produce:** `AuditingWmlsPort(inner, log, *, server, xml_store: Optional[AuditXmlStore] = None)`.
  - Asigna `id = uuid4().hex`.
  - Llena la correlación, el HTTP y los tamaños desde `response.call` o `exc.call`.
  - Solo cuando la operación falla llama a `xml_store.put`.

- [ ] **Tests:**
  - Una alta correcta no escribe `audit-xml.jsonl`, y su entrada lleva `correlation_id`, `curves` e `index_range`.
  - Un rechazo -452 guarda `xml_in`, `options_in` y `response` (el cuerpo).
  - Un `ConnectError` guarda `xml_in` y un `error` con el nombre de la excepción.
  - Un `WmlsHttpError` 500 con HTML guarda el HTML en `response`.
  - La rotación conserva 5 archivos y `get` encuentra un id en `.1`.
- [ ] Fallar, implementar, pasar y hacer commit.

### Tarea 4: Columna Correlación y diálogo de detalle

**Files:**
- crear `features/audit/presentation/detail_dialog.py`;
- modificar `audit_panel.py`;
- test `tests/ui/test_audit_detail.py`.

**Interfaces:**
- **Consume:** `AuditXmlStore.get`.
- **Produce:**
  - `AuditPanel(log, gate=None, xml_store=None)` y `AuditPanel.open_detail(row: int) -> AuditDetailDialog`.
  - `AuditDetailDialog(parent, entry, xml: Optional[dict])` con `facts` (QFormLayout), `tabs` (solo si hay XML), `note: QLabel`, `copy_correlation()` y `save_xml(path, which: str)`.

- [ ] **Tests:**
  - La columna «Correlación» muestra 8 caracteres y el tooltip el valor completo.
  - La búsqueda por correlación filtra.
  - El CSV incluye `correlation_id`, `http_status`, `index_range` y `curves`.
  - Detalle de una correcta: sin `tabs` y con la nota «El XML de las operaciones correctas no se guarda».
  - Detalle de un error: pestañas «Enviado» y «Respuesta»; con 100 filas, la vista menciona «60 filas omitidas» y `save_xml` escribe las 100.
  - Detalle de un error sin XML guardado: la nota «ya no está disponible».
  - Detalle de un evento de fuente: solo la ficha.
- [ ] Fallar, implementar, pasar y hacer commit.
- [ ] Hacer capturas en oscuro, claro y letra grande; revisarlas con criterio de ui-review y corregir.

### Tarea 5: Verificación en vivo, documentación y Notion

- [ ] Agregar a `tests/integration/test_live_datastore.py`:
  - una alta SWC-TEST que deja una entrada con `correlation_id` no vacío;
  - una alta rechazada (log con una unidad fuera del diccionario en `logCurveInfo`, -452) que guarda XML con el `-452` en la respuesta.
- [ ] Ejecutar la suite completa con XSD y `WMLS_*`, y comprobar que no quedan restos SWC-TEST.
- [ ] Actualizar `docs/` (sección de Auditoría), crear la página de Notion de la fase 5, hacer push y reportar.
