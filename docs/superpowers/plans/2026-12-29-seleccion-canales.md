# Selección de canales en Transmisión Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Que Transmisión, por fuente, sea el único lugar donde se decide qué canales se envían, con el log creado con todas las curvas del perfil.

**Architecture:** El perfil define curvas. La selección por fuente (`SourceConfig.channels`) elige qué se envía; un destino solo restringe. El envío usa un perfil efectivo (`MappingProfile.only`) cuyos canales seleccionados quedan activos. El log se crea con la definición completa.

**Tech Stack:** Python 3.13, PySide6, pytest, SQLite (cola), JSON (configuración).

**Spec:** `docs/superpowers/specs/2026-12-29-seleccion-canales-design.md` (decisiones D1–D6).

## Global Constraints

- `ChannelMapping.enabled` se conserva en modelo y JSON; nuevos canales `enabled=True`.
- Sin migración de datos guardados.
- Sin commit hasta que el responsable lo pida.
- Credenciales: ninguna prueba usa servidor real; se usan `FakeWmls` y `FakeTransport`.

## Review Focus

- Mnemónico de la fuente que ya no existe en el perfil: nunca enviar el perfil completo; el envío se bloquea con «Sin canales que enviar».
- Canal `enabled=False` marcado explícitamente en Transmisión: sí se envía y su curva existe en el log.
- Log existente creado antes del cambio sin una curva que se marca ahora: sigue el mensaje actual de curvas faltantes.
- Destino con canal propio que la fuente no envía: se restringe, no se amplía.
- Marcar todos los canales sin cambios: se guarda lista vacía (sigue el perfil).

---

### Task 1: Selección efectiva y perfil exacto

**Files:**
- Modify: `features/channel_mapping/domain/mapping.py` (método `only`)
- Modify: `features/wits0_ingestion/domain/destinations.py` (`effective_channels`, `Destination.errors`)
- Test: `tests/unit/test_channel_selection.py`

**Interfaces:**
- Produces: `MappingProfile.only(mnemonics: Sequence[str]) -> MappingProfile`: devuelve el perfil con solo esos canales, todos con `enabled=True`; lista vacía devuelve perfil sin canales (no es «todos»).
- Produces: `effective_channels(source, dest, profile) -> List[str]`: mnemónicos de `profile.channels` en orden del perfil.
  - `base` = `source.channels` si hay lista; si no, `dest.channels` si hay lista; si no, los canales con `enabled=True`.
  - Si hay lista de fuente y de destino: `base = source.channels ∩ dest.channels`.
  - Resultado: `[m for m in all if m in base]`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/unit/test_channel_selection.py
from types import SimpleNamespace
from features.channel_mapping.domain.mapping import ChannelMapping, MappingProfile
from features.wits0_ingestion.domain.destinations import Destination, effective_channels


def _profile():
    return MappingProfile("P", "depth", "0110", "DMEA", "m", [
        ChannelMapping("0113", "ROPA", "m/h"),
        ChannelMapping("0121", "SPPA", "kPa", enabled=False),
        ChannelMapping("0142", "TQA", "N.m"),
    ])


def _dest(channels=()):
    return Destination(name="D", server="s", well="w", wellbore="b", log="l", channels=list(channels))


def test_only_keeps_exact_selection_and_enables_it():
    out = _profile().only(["SPPA"])
    assert [c.mnemonic for c in out.channels] == ["SPPA"]
    assert out.channels[0].enabled is True


def test_only_with_empty_list_has_no_channels_not_all():
    assert _profile().only([]).channels == []


def test_default_selection_is_enabled_channels():
    src = SimpleNamespace(channels=[])
    assert effective_channels(src, _dest(), _profile()) == ["ROPA", "TQA"]


def test_source_explicit_list_may_include_disabled_channel():
    src = SimpleNamespace(channels=["SPPA", "ROPA"])
    assert effective_channels(src, _dest(), _profile()) == ["ROPA", "SPPA"]


def test_destination_restricts_source_selection_never_widens_it():
    src = SimpleNamespace(channels=["ROPA", "TQA"])
    assert effective_channels(src, _dest(["TQA", "SPPA"]), _profile()) == ["TQA"]


def test_stale_mnemonic_in_source_resolves_to_nothing():
    src = SimpleNamespace(channels=["BORRADO"])
    assert effective_channels(src, _dest(), _profile()) == []
```

- [ ] **Step 2: Run to verify they fail**

Run: `pytest tests/unit/test_channel_selection.py -v`
Expected: FAIL (`only` no existe; `effective_channels` devuelve la regla antigua).

- [ ] **Step 3: Implement `only` and the new `effective_channels`**

`only` construye `replace(self, channels=[replace(c, enabled=True) for c in self.channels if c.mnemonic in set(mnemonics)])` con la lista en el orden del perfil. `effective_channels` aplica la regla de «Interfaces».

- [ ] **Step 4: Run to verify they pass**

Run: `pytest tests/unit/test_channel_selection.py -v`
Expected: PASS (6 tests).

- [ ] **Step 5: Verify the rest of the destinations tests**

Run: `pytest tests/unit/test_destinations.py tests/unit/test_server_catalog.py -q`
Expected: la prueba de precedencia «destino sustituye a la fuente» falla. Actualízala a la regla de restricción y confirma que el resto pasa. Anota el cambio en el reporte final.

---

### Task 2: Log con la definición completa

**Files:**
- Modify: `features/channel_mapping/application/feeder.py` (`LogFeeder.__init__` con `definition`, `prepare`)
- Modify: `features/wits0_ingestion/presentation/controller.py` (`create_log`, `_sender`)
- Test: `tests/unit/test_feeder_definition.py`

**Interfaces:**
- Consumes: `MappingProfile.only` (Task 1).
- Produces: `LogFeeder(..., definition: Optional[MappingProfile] = None)`. Si es `None`, usa `profile`.
- `prepare()` crea el log con el índice de `definition` más `definition.channels` (todos, sin importar `enabled`). La revisión de curvas faltantes sigue usando `profile.mnemonics()` (selección).

- [ ] **Step 1: Write the failing test**

Usa el mismo patrón de `tests/integration/test_outage_recovery.py` (`FakeWmls`, `SpoolStore` si hace falta). Prueba: con `definition` de tres canales (uno `enabled=False`) y `profile = definition.only(["ROPA"])`, `prepare()` crea el log y las curvas creadas son índice + los tres canales.

```python
def test_prepare_creates_log_with_every_curve_of_the_definition(fake_port, target):
    definition = _profile()                    # ROPA, SPPA (enabled=False), TQA
    selected = definition.only(["ROPA"])
    feeder = LogFeeder(fake_port, selected, target, DataObjectCap(), definition=definition)
    assert feeder.prepare() == "created"
    assert fake_port.created_curves() == ["DMEA", "ROPA", "SPPA", "TQA"]
```

Nota: `fake_port.created_curves()` no existe en `FakeWmls`. Añade el método en `tests/unit/fakes.py` que devuelva los mnemónicos de la última `log_xml` creada.

- [ ] **Step 2: Run to verify it fails**

Run: `pytest tests/unit/test_feeder_definition.py -v`
Expected: FAIL (`definition` no existe).

- [ ] **Step 3: Implement**

En `prepare`, cambia la lista de curvas de creación a `[o.Curve(d.index_mnemonic, d.index_unit, ...), *[o.Curve(c.mnemonic, c.unit) for c in d.channels]]`, con `d = self.definition`. En `create_log`, usa `profile.channels` en lugar de `profile.active()`. En `_sender`, pasa `definition=profile` y usa `profile.only(channels)` en vez de `profile.subset(channels)`.

- [ ] **Step 4: Run to verify it passes**

Run: `pytest tests/unit/test_feeder_definition.py tests/integration -q`
Expected: PASS.

---

### Task 3: Transmisión muestra y guarda la selección

**Files:**
- Modify: `features/transmission/presentation/transmission_panel.py` (`_fill_channel_rows`, `_update_channel_summary`, `_save_channels`, `_set_all`, líneas con `profile.active()`)
- Test: `tests/ui/test_transmission_selection.py`

**Interfaces:**
- Consumes: `effective_channels` (Task 1), `profile.channels`.

- [ ] **Step 1: Write the failing tests**

```python
def test_transmission_lists_every_channel_of_the_profile(app, panel, profile_with_disabled):
    rows = panel.channel_rows()            # helper de prueba: mnemónicos en orden
    assert "SPPA" in rows                  # canal enabled=False aparece
    assert panel.checked_mnemonics() == ["ROPA", "TQA"]   # por defecto, solo los habilitados

def test_checking_disabled_channel_saves_explicit_list(app, panel, profile_with_disabled):
    panel.set_checked("SPPA", True)
    assert panel.saved_channels() == ["ROPA", "SPPA", "TQA"]

def test_all_default_checked_saves_empty_list(app, panel, profile_with_disabled):
    panel.set_checked("SPPA", False)
    assert panel.saved_channels() == []
```

Nota: `channel_rows`, `checked_mnemonics`, `set_checked` y `saved_channels` son helpers de prueba que lee el panel. Si no existen, añádelos en la prueba con los widgets actuales (`channel_table`, `c.set_channels`).

- [ ] **Step 2: Run to verify they fail**

Run: `pytest tests/ui/test_transmission_selection.py -v`
Expected: FAIL.

- [ ] **Step 3: Implement**

En `_fill_channel_rows`, recorre `profile.channels`. Por defecto marca `ch.enabled`; con lista propia, marca `ch.mnemonic in chosen`. En `_save_channels`, calcula `default = {c.mnemonic for c in profile.channels if c.enabled}`; guarda `[]` si `set(checked) == default`, si no la lista marcada. En `_update_channel_summary`, el total es `len(profile.channels)`. Sustituye los demás `profile.active()` de este archivo por `profile.channels`.

- [ ] **Step 4: Run to verify they pass**

Run: `pytest tests/ui/test_transmission_selection.py tests/ui/test_transmission_panel.py -q`
Expected: PASS (las pruebas antiguas que contaban `active()` se actualizan donde el total cambió).

---

### Task 4: Quitar la columna «Activo» de Mapeo

**Files:**
- Modify: `features/channel_mapping/presentation/mapping_panel.py` (`COL_*`, `_fill_row` ~573, `_read_form` ~665, `_save`/`_channel_menu` ~822)
- Test: `tests/ui/test_mapping_no_active_column.py`

**Interfaces:**
- Produces: `COL_CODE, COL_MNEMONIC, COL_ARRIVES, COL_SENDS, COL_OFFSET, COL_DESC = range(6)`.
- Al leer la tabla, `enabled` se toma del valor guardado en la fila (`_ENABLED` en `COL_CODE`), o `True` si la fila es nueva.

- [ ] **Step 1: Write the failing test**

```python
def test_mapping_table_has_no_active_checkbox(app, panel):
    headers = [panel.channels.horizontalHeaderItem(c).text() for c in range(panel.channels.columnCount())]
    assert "Activo" not in headers

def test_saving_keeps_enabled_value_of_existing_channel(app, panel, profile_with_disabled):
    panel.show_profile("P")
    saved = panel._read_form()
    assert [c.enabled for c in saved.channels] == [True, False, True]
```

- [ ] **Step 2: Run to verify it fails**

Run: `pytest tests/ui/test_mapping_no_active_column.py -v`
Expected: FAIL.

- [ ] **Step 3: Implement**

Renumera `COL_*` y elimina el `QTableWidgetItem` del check. Guarda `enabled` en la fila con `setData(_ENABLED, ch.enabled)` en `COL_CODE`. Al leer, `enabled = item.data(_ENABLED)` y `True` si no hay dato. Actualiza `_COLUMN_TIPS` y las referencias de columna en el resto del archivo.

- [ ] **Step 4: Run to verify it passes**

Run: `pytest tests/ui/test_mapping_no_active_column.py tests/ui -q -k mapping`
Expected: PASS.

---

### Task 5: Destinos usan la definición completa

**Files:**
- Modify: `features/wits0_ingestion/domain/destinations.py` (`Destination.errors`: `known` y `sent` con `profile.channels`)
- Modify: `features/transmission/presentation/destination_editor.py` (línea ~143)
- Modify: `features/wits0_ingestion/presentation/destination_dialog.py` (línea ~116)
- Test: añadir a `tests/unit/test_destinations.py`

- [ ] **Step 1: Write the failing test**

```python
def test_destination_may_reference_disabled_channel_of_profile():
    p = _profile()  # SPPA enabled=False
    d = Destination(name="D", server="s", well="w", wellbore="b", log="l", channels=["SPPA"])
    assert d.errors(profile=p) == []
```

- [ ] **Step 2: Run to verify it fails**

Run: `pytest tests/unit/test_destinations.py -k disabled -v`
Expected: FAIL.

- [ ] **Step 3: Implement**

Cambia `profile.active()` por `profile.channels` en los tres sitios indicados. Ajusta la firma si el método se llama distinto en tu versión; el criterio es que ningún destino pida canales habilitados.

- [ ] **Step 4: Run to verify it passes**

Run: `pytest tests/unit/test_destinations.py tests/ui/test_destination_editor.py tests/ui/test_destinations_ui.py -q`
Expected: PASS.

---

### Task 6: Verificación completa y reporte

- [ ] **Step 1: Suite completa**

Run: `pytest -q`
Expected: todo en verde; las 47 omitidas siguen omitidas.

- [ ] **Step 2: Render offscreen**

Renderiza el panel de Mapeo y la tabla de Transmisión a 1280×720, oscuro y claro, en `/tmp/seleccion_shots/`. Revisa que no quede la columna «Activo» y que la tabla de Transmisión muestre todos los canales.

- [ ] **Step 3: Actualizar el plan y la página de Notion**

Marca cada tarea con su resultado en este archivo y registra P-13 en la página de propuestas (sin commit, hasta que el responsable lo pida).
