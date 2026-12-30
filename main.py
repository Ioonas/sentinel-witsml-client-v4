"""Punto de entrada y composición raíz de Sentinel WITSML Client v4."""
import time
import logging
import sys
from datetime import datetime

from pathlib import Path

from urllib.parse import urlparse

from PySide6.QtCore import QStandardPaths, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication

from features.audit.adapters.audit_log import AuditLog
from features.audit.adapters.audit_xml_store import AuditXmlStore
from features.transmission_queue.adapters.sqlite_spool import SpoolStore
from features.wits0_recording.adapters.recording_store import RecordingStore
from features.transmission_queue.domain.volume import describe
from features.audit.adapters.auditing_port import AuditingWmlsPort
from features.audit.presentation.audit_panel import AuditPanel
from features.channel_mapping.adapters.profile_files import ProfileFileError, read_profiles
from features.channel_mapping.presentation.mapping_panel import MappingPanel
from features.settings.presentation.settings_panel import SettingsPanel
from features.error_fixes.application.fix_service import FixService
from features.transmission.presentation.transmission_panel import TransmissionPanel
from features.wits0_ingestion.presentation.controller import Wits0Controller
from features.wits0_ingestion.presentation.sources_panel import SourcesPanel
from features.witsml_transmission.adapters.httpx_wmls_client import HttpxWmlsClient
from features.witsml_transmission.presentation.witsml_controller import WitsmlController
from features.witsml_transmission.presentation.witsml_panel import WitsmlPanel
from shared.app_metadata import APP_APPLICATION_ID, APP_NAME, APP_VERSION
from shared.config_store import ConfigStore
from shared.secret_store import default_secret_store
from ui import layout_memory
from ui.drop_routes import PROFILES, SURVEY, ACCEPTED_TEXT, candidates
from ui.main_window import MainWindow
from ui.global_status import Snapshot, backpressure, frames_per_second, last_text, wits0_state, wmls_state
from ui.styles.theme import stylesheet
from ui.styles.tokens import DARK, LIGHT


def config_path() -> Path:
    base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
    return Path(base or Path.home() / ".sentinel-witsml-client") / "config.json"


def apply_theme(theme: str) -> None:
    app = QApplication.instance()
    if app is not None:
        base = app.property("system_font_pt") or app.font().pointSizeF()
        app.setProperty("system_font_pt", base)  # se toma una vez, antes de aplicar la hoja de estilo
        app.setProperty("theme_name", theme)  # los colores de estado de las tablas lo consultan
        app.setStyleSheet(stylesheet(LIGHT if theme == "light" else DARK, base_pt=base))


def _commands(window: MainWindow, wits0) -> list:
    """Menús y paleta Ctrl+K: lo que el operador hace sin buscar el botón."""
    from ui.commands import Command
    from ui.flow_guide import FlowGuide

    def start_all() -> None:
        for source in list(wits0.sources):
            wits0.start(source.name)  # si una fuente está incompleta, el controlador explica qué falta

    def stop_all_by_hand() -> None:
        for name in wits0.running_names():
            wits0.stop(name, manual=True)  # detenida a mano: no se reanuda al abrir la app

    def reconnect() -> None:
        for name in wits0.running_names():
            wits0.stop(name, manual=False)
            wits0.start(name)

    def preferences() -> None:
        names = [window.nav.item(i).text() for i in range(window.nav.count())]
        window.nav.setCurrentRow(names.index("Configuración"))

    def guide() -> None:
        FlowGuide(window, first_time=False).exec()

    return [
        Command("Salir de la aplicación", "Archivo", "Ctrl+Q", window.close),
        Command("Iniciar todas las fuentes", "Conexión", "Ctrl+Shift+I", start_all),
        Command("Detener todas las fuentes", "Conexión", "Ctrl+Shift+D", stop_all_by_hand),
        Command("Reconectar las fuentes activas", "Conexión", "Ctrl+Shift+R", reconnect),
        Command("Preferencias…", "Herramientas", "Ctrl+,", preferences),
        Command("Guía de primeros pasos", "Ayuda", "F1", guide),
        *window.section_commands(),
    ]


def build_window(step=lambda text: None) -> MainWindow:
    step("Abriendo la auditoría…")
    layout_memory.use(config_path().parent / "layout.json")  # antes de crear los paneles: restauran sus divisores
    audit = AuditLog(config_path().parent / "audit.jsonl")
    audit_xml = AuditXmlStore(config_path().parent / "audit-xml.jsonl")  # solo el XML de los errores
    store = ConfigStore(config_path())
    holder = {}
    # Toda escritura al servidor (panel WMLS y fuentes WITS0) pasa por la auditoría.
    def open_port(url: str, user: str, pwd: str):
        return AuditingWmlsPort(
            HttpxWmlsClient(url, user, pwd, timeout=holder["wits0"].config.settings.request_timeout_s),
            audit, server=url, xml_store=audit_xml)

    controller = WitsmlController(open_port)
    # Las contraseñas de otros servidores (destinos) se guardan cifradas con DPAPI junto a la configuración.
    settings = store.load().settings
    step("Abriendo la cola en disco y la grabación WITS0…")
    data_dir = Path(settings.queue_dir or config_path().parent)
    spool = SpoolStore(data_dir / "cola.db")  # cola en disco (gzip)
    recording = RecordingStore(data_dir / "grabacion-wits0.db")  # lo que llega por WITS0, sin mapear
    wits0 = Wits0Controller(store, controller, port_factory=open_port,
                            secrets=default_secret_store(config_path().parent), audit=audit, spool=spool,
                            recording=recording)
    holder["wits0"] = wits0
    step("Preparando las secciones…")
    mapping = MappingPanel(wits0)
    fixer = FixService(wits0)  # módulo de corrección de errores (Auditoría y Transmisión)
    transmission = TransmissionPanel(wits0, fixer=fixer)
    sources = SourcesPanel(wits0)
    # Orden del dato: entra por la fuente, se mapea, se transmite y se audita.
    sections = [
        ("Fuentes WITS0", sources),
        ("Mapeo de canales", mapping),
        ("Transmisión", transmission),
        ("Auditoría", AuditPanel(audit, gate=wits0.gate, xml_store=audit_xml, fixer=fixer)),
        ("Servidor WMLS", WitsmlPanel(controller, defaults=wits0, gate=wits0.gate)),
        ("Configuración", SettingsPanel(wits0, data_dir=config_path().parent, on_theme=apply_theme)),
    ]
    window = MainWindow(sections)
    layout_memory.remember_window("ventana", window)
    window.install_commands(_commands(window, wits0))

    def open_profile(name: str) -> None:  # «Editar en Mapeo» desde Transmisión
        window.nav.setCurrentRow([t for t, _ in sections].index("Mapeo de canales"))
        mapping.show_profile(name)

    transmission.open_profile.connect(open_profile)

    def create_profile() -> None:  # «Crear perfil…» de los primeros pasos de Transmisión
        window.nav.setCurrentRow([t for t, _ in sections].index("Mapeo de canales"))
        name = mapping._open_wizard()
        if not name:
            return
        wits0.save_profile_by_name(name)
        # De vuelta a Transmisión; la fuente elegida sin perfil toma el nuevo (recibir primero, mapear después).
        cfg = transmission._source()
        if cfg is not None and not cfg.profile_name and not wits0.is_sending(cfg.name):
            wits0.set_profile(cfg.name, name)
        window.nav.setCurrentRow([t for t, _ in sections].index("Transmisión"))
        if cfg is not None:
            transmission.select(cfg.name)

    transmission.open_mapping.connect(create_profile)

    def open_transmission(name: str) -> None:  # «Abrir en Transmisión» desde Fuentes WITS0
        window.nav.setCurrentRow([t for t, _ in sections].index("Transmisión"))
        transmission.select(name)

    sources.open_transmission.connect(open_transmission)

    # Lo creado desde Transmisión (pozo, wellbore, log) aparece en el árbol del panel si es el mismo servidor.
    witsml_panel = window.page("Servidor WMLS")
    wits0.remote_changed.connect(
        lambda url, key: witsml_panel.reload_node(key) if controller.url and controller.url == url else None)

    def compress_audit() -> None:  # la auditoría vieja pasa a .gz mensuales (al abrir y cada 24 h)
        days, now = wits0.config.settings.audit_compress_days, datetime.now().astimezone()
        try:
            audit.compress(days, now)
            audit_xml.compress(days, now)
        except OSError as exc:  # p. ej. archivo abierto por otro programa: se reintenta mañana
            logging.getLogger(__name__).warning("No se pudo comprimir la auditoría: %s", exc)

    compress_audit()
    QTimer.singleShot(3000, wits0.check_servers)  # estado en línea de los servidores poco después de abrir
    window._audit_timer = QTimer(window)
    window._audit_timer.setInterval(24 * 3600 * 1000)
    window._audit_timer.timeout.connect(compress_audit)
    window._audit_timer.start()
    if wits0.sources:  # ya hay transmisiones: se abre donde se trabaja a diario
        window.nav.setCurrentRow([t for t, _ in sections].index("Transmisión"))
    window.running_sources = lambda: wits0.running_names()
    window.queued_rows = lambda: sum(wits0.queued(s.name) for s in wits0.sources)
    _wire_status(window, controller, wits0)
    _wire_indicators(window, controller, wits0)
    _wire_empty_actions(window)
    _wire_shortcuts(window)
    window.drop_handler = lambda paths: handle_drop(window, paths)
    window._controller = controller  # mantiene vivos los controladores
    window._wits0 = wits0
    return window


def handle_drop(window: MainWindow, paths: list) -> str:
    """Arrastrar archivos a la ventana: perfiles a Mapeo, encuestas al Explorador. Devuelve el mensaje de barra."""
    for path in paths:
        routes = candidates(path)
        if not routes:
            return f"No se importó «{Path(path).name}». {ACCEPTED_TEXT}"
        if PROFILES in routes:
            try:
                read_profiles(path)
            except ProfileFileError:
                routes = tuple(r for r in routes if r != PROFILES)  # no es de perfiles: probar como encuesta
            else:
                window.go_to("Mapeo de canales")
                window.page("Mapeo de canales").import_path(path)
                continue
        if SURVEY in routes:
            window.go_to("Servidor WMLS")
            return window.page("Servidor WMLS").import_survey(path)
    return ""


def _wire_empty_actions(window: MainWindow) -> None:
    """Estados vacíos que apuntan a otra sección: el botón lleva a donde se resuelve."""
    window.page("Auditoría").empty_hint.setAction(
        "Ir a Transmisión", lambda: window.go_to("Transmisión"),
        "Pasa a Transmisión para enviar datos a un servidor")


def plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _wire_status(window: MainWindow, controller: WitsmlController, wits0: Wits0Controller) -> None:
    """Barra inferior: conexión al servidor y fuentes activas, visibles desde cualquier sección."""
    state = {"server": "Sin conexión al servidor"}

    def refresh(*_) -> None:
        sending, running = wits0.sending_names(), wits0.running_names()
        parts = []  # la conexión al servidor la muestra el semáforo WMLS de la barra
        if sending:
            parts.append(plural(len(sending), "fuente enviando", "fuentes enviando"))
        if len(running) > len(sending):
            parts.append(plural(len(running) - len(sending), "fuente monitoreando", "fuentes monitoreando"))
        window.set_status("  ·  ".join(parts) or "Listo")

    def connected(info) -> None:
        state["server"] = f"● Conectado a {urlparse(info.url).hostname or info.url}"
        refresh()

    def disconnected() -> None:
        state["server"] = "Sin conexión al servidor"
        refresh()

    def volume(report) -> None:
        window.set_queue(describe(report), report.level)

    controller.connected.connect(connected)
    controller.disconnected.connect(disconnected)
    wits0.volume.connect(volume)
    wits0.running_changed.connect(refresh)
    refresh()


def _wire_indicators(window: MainWindow, controller: WitsmlController, wits0: Wits0Controller) -> None:
    """Barra inferior: semáforos WITS0 y WMLS, tramas/s, último dato y backpressure. Se refresca cada segundo."""
    seen = {"metrics": {}, "states": {}, "error_at": None, "connected": False, "server_error": False}
    history: list = []  # (instante, filas en cola) de los últimos segundos

    def on_metrics(name, snap) -> None:
        seen["metrics"][name] = (snap, time.monotonic())

    def on_send_state(name, state) -> None:
        seen["states"][name] = [d.get("state", "") for d in state.get("destinations", [])]

    def on_wits0_error(_name, _message) -> None:
        seen["error_at"] = time.monotonic()

    def on_connected(_info) -> None:
        seen["connected"], seen["server_error"] = True, False

    def on_disconnected() -> None:
        seen["connected"], seen["server_error"] = False, False

    def on_server_error(_message) -> None:
        seen["server_error"] = True

    def on_server_ok(*_args) -> None:
        # Una operación que el servidor sí respondió quita el error de la barra inferior.
        seen["server_error"] = False

    def tick() -> None:
        now = time.monotonic()
        running = list(window.running_sources())
        ages, metrics = [], []
        for name in running:
            if name in seen["metrics"]:
                snap, at = seen["metrics"][name]
                metrics.append(snap)
                if snap.get("last_age_s") is not None:
                    ages.append(snap["last_age_s"] + (now - at))  # la edad se cuenta desde que se emitió
        age = min(ages) if ages else None
        history.append((now, window.queued_rows()))
        history[:] = [h for h in history if h[0] >= now - 30]
        states = [s for name in running for s in seen["states"].get(name, [])]
        recent_error = seen["error_at"] is not None and now - seen["error_at"] < 10
        theme = QApplication.instance().property("theme_name") or "dark"
        window.indicators.show_state(Snapshot(
            wits0=wits0_state(len(running), age, recent_error),
            wmls=wmls_state(seen["connected"], seen["server_error"]),
            rate=f"{frames_per_second(metrics):g}".replace(".", ","),
            last=last_text(age),
            pressure=backpressure(states, history, now)), theme)

    wits0.metrics.connect(on_metrics)
    wits0.send_state.connect(on_send_state)
    wits0.error.connect(on_wits0_error)
    controller.connected.connect(on_connected)
    controller.disconnected.connect(on_disconnected)
    controller.error.connect(on_server_error)
    for ok_signal in (controller.saved, controller.deleted, controller.children_loaded,
                      controller.details_loaded, controller.folder_loaded, controller.view_loaded):
        ok_signal.connect(on_server_ok)
    window._status_timer = QTimer(window)
    window._status_timer.timeout.connect(tick)
    window._status_timer.start(1000)
    tick()


def _wire_shortcuts(window: MainWindow) -> None:
    """F5 actualiza, Ctrl+F busca y Ctrl+S guarda en la sección visible."""
    def act(attr: str, method: str) -> None:
        page = window.pages.currentWidget()
        target = getattr(page, attr, None)
        if target is not None and target.isEnabled() and target.isVisible():
            getattr(target, method)()

    for key, attr, method in (("F5", "refresh_btn", "click"), ("Ctrl+F", "search", "setFocus"),
                              ("Ctrl+S", "save_btn", "click"), ("Ctrl+N", "new_btn", "click")):
        shortcut = QShortcut(QKeySequence(key), window)
        shortcut.activated.connect(lambda a=attr, m=method: act(a, m))


def after_show(window: MainWindow) -> None:
    """Ya con la ventana a la vista: reanuda lo que estaba en marcha y, la primera vez, explica el flujo."""
    wits0 = window._wits0
    resumed = wits0.resume_on_open()
    if resumed:
        window.set_status(f"Reanudadas al abrir: {', '.join(resumed)}")
    settings = wits0.config.settings
    if not settings.guide_seen and not wits0.sources:
        from ui.flow_guide import FlowGuide
        guide = FlowGuide(window, first_time=True)
        guide.exec()
        if guide.dont_show.isChecked():
            settings.guide_seen = True
            wits0._save_config()


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setDesktopFileName(APP_APPLICATION_ID)
    app.setStyle("Fusion")
    from ui.splash import Splash
    theme = ConfigStore(config_path()).load().settings.theme
    splash = Splash(theme)
    splash.show()
    splash.set_step("Leyendo la configuración…")
    window = build_window(splash.set_step)
    apply_theme(window._wits0.config.settings.theme)
    app.aboutToQuit.connect(window._wits0.stop_all)  # cierra sockets y envía lo pendiente
    splash.set_step("Listo")
    splash.finish(window, lambda: after_show(window))
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
