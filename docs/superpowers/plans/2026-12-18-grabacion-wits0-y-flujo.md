# Grabación WITS0 y flujo de trabajo — plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans (ejecución nativa, elegida en proyectos anteriores). Pasos con `- [ ]`.

**Goal:** grabar lo que llega por WITS0, transmitir después desde lo grabado, reanudar al abrir, guía y splash, repaso a log por tiempo y ajustes pendientes.

**Architecture:** feature nueva `features/wits0_recording` (adaptador SQLite + grabador); el `Pipeline` alimenta al grabador y reparte un backfill antes de lo vivo; el controlador gana `transmit`/`stop_sending`/`resume_on_open`; presentación en Transmisión, Configuración y `ui/`.

**Tech Stack:** Python 3.14, PySide6, sqlite3, gzip, pytest-qt.

**Spec:** `docs/superpowers/specs/2026-12-18-grabacion-wits0-y-flujo-design.md`

## Global Constraints

- Textos en español; commits descriptivos con las líneas Co-Authored-By y Claude-Session.
- Nada de contraseñas en repo, memoria o pruebas; en vivo solo `WMLS_PASS` y escrituras con prefijo `SWC-TEST`, borradas al terminar.
- Renders a 1280×720 en oscuro, claro y tipografía grande.

## Review Focus

1. Backfill con tramas cuyo índice de profundidad retrocede → van al log de repaso, no se pierden ni se duplican.
2. Pulsar Transmitir dos veces o detener durante el backfill → no se envían tramas dos veces; el resto del backfill se descarta y se audita.
3. Disco lleno o archivo de grabación dañado → la recepción sigue (se audita y se deja de grabar).
4. App cerrada con una fuente detenida a mano → no se reanuda.
5. Fuente en monitoreo con perfil editado → se permite; transmitiendo → bloqueado.

---

### Task 1: RecordingStore y Recorder
**Files:** Create `features/wits0_recording/{__init__,adapters/__init__,application/__init__}.py`, `adapters/recording_store.py`, `application/recorder.py`; Test `tests/unit/test_recording.py`.
**Produces:** `RecordingStore(path)`: `append(source, frames: List[Tuple[datetime, dict, str]]) -> int`, `summary(source) -> RecordingSummary(frames, first_at, last_at, bytes)`, `frames(source, since=None, until=None) -> Iterator[Tuple[datetime, dict]]`, `count(source, since, until) -> int`, `last_frame(source) -> dict`, `prune(now, days, max_bytes) -> int`, `delete(source)`, `export_raw(source, path) -> int`, `rename(old, new)`, `total_bytes()`. `Recorder(store)`: `add(source, received, frame, raw)`, `flush() -> int`, `enabled`, `failed: str`.
- [ ] Tests: `test_append_and_read_in_order`, `test_since_until_filter`, `test_summary_counts`, `test_last_frame_accumulates`, `test_prune_by_days_and_size`, `test_export_raw`, `test_recorder_flush_groups_by_source`, `test_recorder_disk_error_disables_and_reports`.
- [ ] Implementar, pasar, commit.

### Task 2: Pipeline con grabación y backfill
**Files:** Modify `features/wits0_ingestion/application/pipeline.py`; Test `tests/unit/test_pipeline_backfill.py`.
**Produces:** `Pipeline(..., on_received: Callable[[dict, datetime, str], None])`; `Pipeline.backfill(frames: Iterator, total: int)`; `dispatch()` reparte primero hasta `BACKFILL_PER_PULSE=2000` del backfill; `backfill_left`, `backfill_done`; `cancel_backfill() -> int`; `add_senders(list)`.
- [ ] Tests: `test_received_frames_go_to_recorder_hook`, `test_backfill_dispatched_before_live`, `test_backfill_limited_per_pulse`, `test_cancel_backfill`, `test_test_frames_not_recorded`.

### Task 3: Controlador: grabar, transmitir, dejar de transmitir, bloqueo solo enviando
**Files:** Modify `controller.py`, `shared/config_store.py` (Settings, SourceConfig/Destination campos); Test `tests/ui/test_recording_ctrl.py`, update `test_profile_lock.py`.
**Produces:** `Wits0Controller(..., recording: Optional[RecordingStore])`, `recording_summary(name)`, `transmit(name, since=None)`, `stop_sending(name)`, `can_transmit(name) -> List[str]` (problemas), `backfill_count(name, since)`, `export_recording`, `delete_recording`, `last_frame` cae a lo grabado. Auditoría `BackfillStarted`, `BackfillDone`, `BackfillCancelled`, `RecordingFailed`.
- [ ] Tests: graba en monitoreo; transmit agrega emisores sin reiniciar transporte; transmit con since envía lo grabado y luego lo vivo sin duplicar; stop_sending sigue grabando; perfil editable en monitoreo; prune por timer.

### Task 4: Reanudar al abrir y abrir con Windows
**Files:** Modify controller, `features/settings/...` (panel), create `shared/autostart.py`; Test `tests/unit/test_autostart.py`, `tests/ui/test_resume.py`.
**Produces:** `resume_on_open() -> List[str]`; `was_running` persistido; `autostart.set_enabled(bool, exe) / is_enabled()` con backend inyectable (`winreg` en Windows).
- [ ] Tests: reanuda solo las que estaban en marcha y con la opción; detener a mano no reanuda; `stop_all` al cerrar conserva `was_running`; audita `TransmissionResumed`.

### Task 5: Repaso a log por tiempo
**Files:** Modify `feeder.py` (`on_frame` devuelve motivo), `fanout.py`, `mapping.py` (`review_profile(profile) -> MappingProfile`), `destinations.py` (`review_log`), `not_sent.py`; Test `tests/unit/test_review_log.py`.
- [ ] Tests: `test_review_profile_time_index_with_depth_curve`, `test_out_of_order_goes_to_review`, `test_without_index_goes_to_review`, `test_review_disabled_counts_as_before`, `test_time_profile_has_no_review`.

### Task 6: Interfaz de Transmisión, Configuración y primer arranque
**Files:** `transmission_panel.py`, `destination_editor.py`, `servers_group.py`, `sources_panel.py`, `mapping_wizard.py`, `settings_panel.py`, `main.py`; create `features/transmission/presentation/transmit_dialog.py`, `ui/flow_guide.py`, `ui/splash.py`; Tests `tests/ui/test_transmit_dialog.py`, `test_flow_guide.py`, `test_splash.py`, `test_first_run.py`.
- [ ] Tarjeta Fuente con grabación y menú; botón Transmitir/Dejar de transmitir; diálogo «¿Desde cuándo?».
- [ ] Seis cambios de primer arranque y Primeros pasos en orden recibir-primero con «Te falta».
- [ ] Guía y splash; Configuración › Grabación e Inicio.

### Task 7: Ajustes
- [ ] Scroll de Editar destino/Trayectoria; barra de error compacta; rangos ≥ 0 en plantillas; RowsNotSent horario.

### Task 8: Validación y entrega
- [ ] Suite completa; operación simulada con todos los casos (incluye grabar→mapear→transmitir desde lo grabado, repaso, reanudar); renders; en vivo si `WMLS_PASS`; docs; Notion; push.
