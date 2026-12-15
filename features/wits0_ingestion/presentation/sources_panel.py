"""Panel "Fuentes WITS0": fuentes de datos, consola en vivo y estado del envío."""
from dataclasses import replace
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from PySide6.QtCore import QRect, Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QFrame,
    QAbstractSpinBox,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from datetime import datetime, timezone

from features.channel_mapping.domain.mapping import clock_check
from features.wits0_ingestion.domain.sources import BAUD_RATES, TRANSPORT_LABELS, SourceConfig, TransportKind
from features.channel_mapping.domain.mapping import MappingProfile
from features.wits0_ingestion.adapters.serial_tools import serial_ports
from features.wits0_ingestion.domain.destinations import Destination
from features.wits0_ingestion.presentation.controller import Wits0Controller
from features.wits0_ingestion.presentation.destination_dialog import DestinationDialog
from features.wits0_ingestion.presentation.sparkline import MAX_POINTS, SparklineDelegate, TrendHistory
from shared.licensing import AllowAllGate, LicenseGate, Module, requirement_hint

_KINDS = list(TRANSPORT_LABELS)
_STATE_TEXT = {
    "connecting": ("Conectando…", "busy"), "connected": ("Recibiendo", "ok"), "listening": ("Esperando datos", "busy"),
    "reconnecting": ("Reconectando…", "busy"), "error": ("Error", "error"), "stopped": ("Detenida", "idle"),
}
CONSOLE_LINES = 2000


# Lo que se vigila primero (estado y cola) a la izquierda; servidor al final, recortado si no cabe.
_DEST_COLUMNS = ["Destino", "Estado", "Enviadas", "En cola", "Errores", "Latencia", "Último índice", "Log", "Servidor"]
_DEST_STATE = {
    "ready": ("Al día", "success_text"), "sending": ("Enviando", "success_text"),
    "waiting": ("Esperando para reintentar", "warning_text"), "auth": ("Contraseña rechazada", "danger_text"),
    "data_error": ("Rechazado por el servidor", "danger_text"), "paused": ("Pausado", ""),
    "stopped": ("Detenido", ""),
}


class PasswordDialog(QDialog):
    def __init__(self, parent: Optional[QWidget], dest: Destination) -> None:
        super().__init__(parent)
        self.setWindowTitle("Contraseña del servidor")
        form = QFormLayout(self)
        form.addRow(QLabel(f"{dest.server_label()}\n{dest.url}"))
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.remember = QCheckBox("Guardar la contraseña cifrada en este equipo")
        self.remember.setChecked(True)
        form.addRow("Contraseña", self.password)
        form.addRow("", self.remember)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Guardar")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)
        ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        ok.setEnabled(False)
        self.password.textChanged.connect(lambda t: ok.setEnabled(bool(t)))


class SourceDialog(QDialog):
    def __init__(self, parent: Optional[QWidget], profiles, config: Optional[SourceConfig] = None,
                 existing_names=(), gate: Optional[LicenseGate] = None,
                 profile_lookup: Callable[[str], Optional[MappingProfile]] = lambda name: None,
                 has_password: Callable[[Destination], bool] = lambda d: False,
                 tester=None, link_tester=None, port_lister=None, serial_detector=None,
                 queued: Callable[[Destination], int] = lambda d: 0, connection_only: bool = False) -> None:
        super().__init__(parent)
        # connection_only: solo la conexión; perfil, canales y destinos se editan en la sección Transmisión.
        self._connection_only = connection_only
        self._base = config
        self._queued = queued
        self.discarded: List[Destination] = []  # destinos quitados con datos en cola: se descartan al guardar
        self.gate = gate or AllowAllGate()
        self._link_tester, self._port_lister, self._serial_detector = link_tester, port_lister, serial_detector
        self._profile_lookup, self._has_password, self._tester = profile_lookup, has_password, tester
        self.setWindowTitle("Editar fuente" if config else "Nueva fuente WITS0")
        self.setMinimumWidth(520)
        self._original = config.name if config else ""
        self._existing = set(existing_names) - {self._original}
        cfg = config or SourceConfig("", TransportKind.TCP_CLIENT)
        root = QVBoxLayout(self)
        # El diálogo nunca queda más chico que su contenido (filas que aparecen, informe de varias líneas).
        root.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)

        conn = QGroupBox("Conexión")
        f = QFormLayout(conn)
        self.name = QLineEdit(cfg.name)
        self.kind = QComboBox()
        self.kind.addItems([TRANSPORT_LABELS[k] for k in _KINDS])
        self.kind.setCurrentIndex(_KINDS.index(cfg.kind))
        if not self.gate.allows(Module.SERIAL):
            item = self.kind.model().item(_KINDS.index(TransportKind.SERIAL))
            item.setEnabled(False)
            item.setToolTip(requirement_hint(Module.SERIAL))
        self.host = QLineEdit(cfg.host)
        self.bind_host = QLineEdit(cfg.bind_host)
        self.bind_host.setToolTip("0.0.0.0 escucha en todas las interfaces de red del equipo.")
        self.port = QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(cfg.port)
        self.port.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.serial_port = QLineEdit(cfg.serial_port)
        self.serial_port.setPlaceholderText("COM3")
        # Puerto, puertos detectados y botones en un widget contenedor (un layout suelto en addRow falla al cerrar).
        serial_box = QWidget()
        sv = QVBoxLayout(serial_box)
        sv.setContentsMargins(0, 0, 0, 0)
        top, bottom = QHBoxLayout(), QHBoxLayout()
        sv.addLayout(top)
        sv.addLayout(bottom)
        self.port_choices = QComboBox()
        self.port_choices.addItem("Puertos detectados…", "")
        self.port_choices.hide()
        self.detect_ports_btn = QPushButton("Detectar puertos")
        self.detect_ports_btn.setToolTip("Lista los puertos serie de este equipo.")
        self.detect_speed_btn = QPushButton("Detectar velocidad")
        self.detect_speed_btn.setToolTip("Prueba velocidades y formatos comunes hasta encontrar tramas WITS0 "
                                         "(unos segundos por intento).")
        top.addWidget(self.serial_port, 1)
        top.addWidget(self.port_choices, 2)
        bottom.addWidget(self.detect_ports_btn)
        bottom.addWidget(self.detect_speed_btn)
        bottom.addStretch(1)
        self.serial_box = serial_box
        self.baudrate = QComboBox()
        self.baudrate.addItem("Automática")
        self.baudrate.addItems([str(b) for b in BAUD_RATES])
        self.baudrate.setCurrentText("Automática" if cfg.auto_baud else str(cfg.baudrate))
        self.baudrate.setItemData(0, "Al iniciar prueba todas las velocidades y formatos admitidos y usa el primero "
                                     "que da tramas WITS0; recuerda el último encontrado.", Qt.ItemDataRole.ToolTipRole)
        self._last_baud = cfg.baudrate
        self.framing = QComboBox()
        self.framing.addItems(["8N1", "7E1", "7O1", "8E1", "8O1", "8N2"])
        self.framing.setCurrentText(f"{cfg.bytesize}{cfg.parity}{cfg.stopbits}")
        f.addRow("Nombre", self.name)
        f.addRow("Transporte", self.kind)
        f.addRow("Dirección del equipo", self.host)
        f.addRow("Escuchar en", self.bind_host)
        f.addRow("Puerto", self.port)
        f.addRow("Puerto serie", serial_box)
        f.addRow("Velocidad", self.baudrate)
        f.addRow("Formato", self.framing)
        self.conn_form = f
        test_row = QWidget()
        tr = QHBoxLayout(test_row)
        tr.setContentsMargins(0, 0, 0, 0)
        self.test_link_btn = QPushButton("Probar enlace")
        self.test_link_btn.setToolTip("Escucha 5 s con estos datos, sin guardar la fuente ni enviar nada al servidor.")
        tr.addWidget(self.test_link_btn)
        tr.addStretch(1)
        f.addRow("", test_row)
        self.link_result = QLabel()
        self.link_result.setWordWrap(True)
        self.link_result.hide()
        f.addRow("", self.link_result)
        self.test_link_btn.setVisible(link_tester is not None)
        self.detect_ports_btn.setVisible(port_lister is not None)
        self.detect_speed_btn.setVisible(serial_detector is not None)
        self.test_link_btn.clicked.connect(self._test_link)
        self.detect_ports_btn.clicked.connect(self._detect_ports)
        self.detect_speed_btn.clicked.connect(self._detect_speed)
        self.port_choices.activated.connect(lambda _: self._choose_port())
        self.port_choices.currentIndexChanged.connect(lambda _: self._choose_port())
        root.addWidget(conn)

        dest = QGroupBox("Envío al servidor (opcional)")
        self.send_box = dest
        d = QVBoxLayout(dest)
        pf = QFormLayout()
        self.profile = QComboBox()
        self.profile.addItem("(solo monitorear)", "")
        for p in profiles:
            self.profile.addItem(p, p)
        self.profile.setCurrentIndex(max(0, self.profile.findData(cfg.profile_name)))
        pf.addRow("Perfil de mapeo", self.profile)
        d.addLayout(pf)
        self.destinations_box = QWidget()
        db = QVBoxLayout(self.destinations_box)
        db.setContentsMargins(0, 0, 0, 0)
        dl = QLabel("Destinos")
        dl.setObjectName("SectionTitle")
        db.addWidget(dl)
        self.destination_list = QListWidget()
        self.destination_list.setMaximumHeight(140)
        self.destination_list.setWordWrap(True)
        db.addWidget(self.destination_list)
        drow = QHBoxLayout()
        self.add_dest_btn = QPushButton("Agregar destino…")
        self.edit_dest_btn = QPushButton("Editar…")
        self.remove_dest_btn = QPushButton("Quitar")
        for b in (self.add_dest_btn, self.edit_dest_btn, self.remove_dest_btn):
            drow.addWidget(b)
        drow.addStretch(1)
        db.addLayout(drow)
        d.addWidget(self.destinations_box)
        root.addWidget(dest)
        if self._connection_only:
            dest.hide()
            note = QLabel("El perfil, los canales y los destinos se configuran en la sección Transmisión.")
            note.setObjectName("Muted")
            note.setWordWrap(True)
            root.addWidget(note)
        self._destinations: List[Destination] = list(cfg.destinations)
        self.pending_passwords: Dict[str, Tuple[Destination, str, bool]] = {}
        self._refresh_destinations()

        self.errors = QLabel()
        self.errors.setObjectName("Error")
        self.errors.setWordWrap(True)
        root.addWidget(self.errors)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        self.save_button().setText("Guardar")
        self.save_button().setObjectName("Primary")
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        root.addWidget(self.buttons)

        for w in (self.name, self.host, self.bind_host, self.serial_port):
            w.textChanged.connect(self._validate)
        self.add_dest_btn.clicked.connect(lambda: self._edit_destination(None))
        self.edit_dest_btn.clicked.connect(lambda: self._edit_destination(self.destination_list.currentRow()))
        self.destination_list.itemDoubleClicked.connect(
            lambda _: self._edit_destination(self.destination_list.currentRow()))
        self.remove_dest_btn.clicked.connect(self._remove_destination)
        self.destination_list.currentRowChanged.connect(lambda _: self._update_dest_buttons())
        for w in (self.kind, self.profile, self.baudrate, self.framing):
            w.currentIndexChanged.connect(self._validate)
        self.port.valueChanged.connect(self._validate)
        self._validate()

    def save_button(self):
        return self.buttons.button(QDialogButtonBox.StandardButton.Save)

    def config(self) -> SourceConfig:
        fr = self.framing.currentText()
        return SourceConfig(
            name=self.name.text().strip(), kind=_KINDS[self.kind.currentIndex()], host=self.host.text().strip(),
            port=self.port.value(), bind_host=self.bind_host.text().strip() or "0.0.0.0",
            serial_port=self.serial_port.text().strip(),
            baudrate=self._last_baud if self._auto_baud() else int(self.baudrate.currentText()),
            auto_baud=self._auto_baud(),
            bytesize=int(fr[0]), parity=fr[1], stopbits=int(fr[2]),
            profile_name=self.profile.currentData() or "",
            destinations=list(self._destinations) if self.profile.currentData() else [],
            channels=list(self._base.channels) if self._base else [])

    def _validate(self) -> None:
        kind = _KINDS[self.kind.currentIndex()]
        serial = kind == TransportKind.SERIAL
        for w in (self.serial_box, self.baudrate, self.framing):
            self.conn_form.setRowVisible(w, serial)
        self.framing.setEnabled(not self._auto_baud())
        self.framing.setToolTip("Se detecta junto con la velocidad." if self._auto_baud() else "")
        self.conn_form.setRowVisible(self.port, not serial)
        self.conn_form.setRowVisible(self.host, kind == TransportKind.TCP_CLIENT)
        self.conn_form.setRowVisible(self.bind_host, kind in (TransportKind.TCP_SERVER, TransportKind.UDP))
        sending = bool(self.profile.currentData())
        self.destinations_box.setVisible(sending)
        self._update_dest_buttons()
        cfg = self.config()
        errors = cfg.errors()
        if cfg.name in self._existing:
            errors.append(f"Ya existe una fuente llamada «{cfg.name}».")
        if sending and not cfg.destinations:
            errors.append("Para enviar, agrega al menos un destino (o elige «solo monitorear»).")
        profile = self._profile_lookup(cfg.profile_name) if sending else None
        for dest in cfg.destinations:
            errors += [f"Destino «{dest.name}»: {e}" for e in dest.errors(profile)]
        if len(cfg.destinations) > 1 and not self.gate.allows(Module.MULTI_SERVER):
            errors.append(f"Enviar a varios servidores: {requirement_hint(Module.MULTI_SERVER)}")
        self.errors.setText("\n".join(f"• {e}" for e in errors))
        self.errors.setVisible(bool(errors))
        self.save_button().setEnabled(not errors)


    # ---- probar y detectar ------------------------------------------------------

    def _auto_baud(self) -> bool:
        return self.baudrate.currentIndex() == 0

    def _show_result(self, text: str, kind: str) -> None:
        self.link_result.setObjectName({"ok": "Success", "error": "Error"}.get(kind, "Muted"))
        self.link_result.style().unpolish(self.link_result)
        self.link_result.style().polish(self.link_result)
        self.link_result.setText(text)
        self.link_result.show()
        # El informe ocupa varias líneas: su alto mínimo se fija según el texto envuelto al ancho disponible,
        # y la restricción de tamaño mínimo del diálogo lo hace crecer (si no, el formulario aplasta las filas).
        width = max(200, self.link_result.width() if self.link_result.isVisible() else self.width() - 160)
        rect = self.link_result.fontMetrics().boundingRect(QRect(0, 0, width, 100000),
                                                           Qt.TextFlag.TextWordWrap, text)
        self.link_result.setMinimumHeight(rect.height() + 4)
        # El mínimo nuevo lo calcula Qt en el siguiente ciclo de eventos: el alto se ajusta entonces.
        QTimer.singleShot(0, self._fit_height)

    def _fit_height(self) -> None:
        needed = self.minimumSizeHint().height()
        if needed > self.height():
            self.resize(self.width(), needed)

    def _test_link(self) -> None:
        self._show_result("Escuchando 5 s…", "busy")
        self.test_link_btn.setEnabled(False)

        def done(report) -> None:
            self.test_link_btn.setEnabled(True)
            mark = {"ok": "✓ ", "busy": "✗ "}.get(report.verdict, "✗ ")
            self._show_result(mark + report.message, "ok" if report.verdict == "ok" else "error")

        self._link_tester(self.config(), done)

    def _detect_ports(self) -> None:
        try:
            ports = self._port_lister()
        except Exception as exc:  # noqa: BLE001 - p. ej. falta pyserial
            self._show_result(f"✗ {exc}", "error")
            return
        self.port_choices.blockSignals(True)
        self.port_choices.clear()
        self.port_choices.addItem(f"{len(ports)} puertos detectados…" if ports else "Sin puertos serie", "")
        for p in ports:
            self.port_choices.addItem(f"{p.device} · {p.description}" if p.description else p.device, p.device)
        self.port_choices.blockSignals(False)
        self.port_choices.setVisible(bool(ports))
        if not ports:
            self._show_result("No se encontraron puertos serie. Revisa el cable o el adaptador USB.", "error")

    def _choose_port(self) -> None:
        device = self.port_choices.currentData()
        if device:
            self.serial_port.setText(device)

    def _detect_speed(self) -> None:
        port = self.serial_port.text().strip()
        if not port:
            self._show_result("✗ Indica o detecta primero el puerto serie.", "error")
            return
        self._show_result(f"Probando velocidades en {port}…", "busy")
        self.detect_speed_btn.setEnabled(False)

        def done(result) -> None:
            self.detect_speed_btn.setEnabled(True)
            if isinstance(result, str):
                self._show_result("✗ " + result, "error")
                return
            self.baudrate.setCurrentText(str(result.baudrate))
            self.framing.setCurrentText(f"{result.bytesize}{result.parity}{result.stopbits}")
            self._show_result(f"✓ {port}: {result.baudrate} {result.bytesize}{result.parity}{result.stopbits}. "
                              + result.report.message, "ok")

        self._serial_detector(port, done)

    # ---- destinos -------------------------------------------------------------

    def add_destination(self, dest: Destination) -> None:
        self._destinations.append(dest)
        self._refresh_destinations()

    def _refresh_destinations(self) -> None:
        keep = self.destination_list.currentRow()
        self.destination_list.clear()
        for d in self._destinations:
            extras = []
            if d.channels:
                extras.append(f"{len(d.channels)} canales")
            if d.depth_offset:
                extras.append(f"desplazamiento {d.depth_offset:+g}")
            if not d.enabled:
                extras.append("pausado")
            tail = f" · {', '.join(extras)}" if extras else ""
            item = QListWidgetItem(f"{d.name} → log {d.log}\n   {d.server_label()}{tail}")
            item.setToolTip(f"Pozo {d.well} · wellbore {d.wellbore} · log {d.log}")
            self.destination_list.addItem(item)
        if self._destinations:
            self.destination_list.setCurrentRow(min(max(keep, 0), len(self._destinations) - 1))
        if hasattr(self, "buttons"):
            self._validate()

    def _update_dest_buttons(self) -> None:
        has = self.destination_list.currentRow() >= 0
        self.edit_dest_btn.setEnabled(has)
        self.remove_dest_btn.setEnabled(has)
        more_ok = not self._destinations or self.gate.allows(Module.MULTI_SERVER)
        self.add_dest_btn.setEnabled(more_ok)
        self.add_dest_btn.setToolTip("" if more_ok else
                                     f"Enviar a varios servidores: {requirement_hint(Module.MULTI_SERVER)}")

    def _edit_destination(self, row: Optional[int]) -> None:
        current = self._destinations[row] if row is not None and row >= 0 else None
        if row is not None and current is None:
            return
        names = [d.name for d in self._destinations]
        dlg = DestinationDialog(self, self._profile_lookup(self.profile.currentData() or ""), current, names,
                                has_password=bool(current) and self._known_password(current), tester=None)
        if self._tester is not None:
            dlg._tester = lambda dest, pwd: self._tester(dest, pwd, dlg.show_test_result)
            dlg.test_btn.show()
        if not dlg.exec():
            return
        dest = dlg.destination()
        if dlg.password_text() is not None:
            self.pending_passwords[dest.secret_key] = (dest, dlg.password_text(), dlg.remember.isChecked())
        if current is None:
            self._destinations.append(dest)
        else:
            self._destinations[row] = dest
        self._refresh_destinations()

    def _known_password(self, dest: Destination) -> bool:
        return dest.secret_key in self.pending_passwords or self._has_password(dest)

    def _remove_destination(self) -> None:
        row = self.destination_list.currentRow()
        if row < 0:
            return
        dest = self._destinations[row]
        queued = self._queued(dest)
        if queued and QMessageBox.question(
                self, "Quitar destino",
                (f"«{dest.name}» tiene {queued:,} filas en cola sin enviar. Al guardar la fuente se descartarán y "
                 "quedará registrado en Auditoría. ¿Quitarlo?").replace(",", " ")) != QMessageBox.StandardButton.Yes:
            return
        if queued:
            self.discarded.append(dest)
        del self._destinations[row]
        self._refresh_destinations()


def _queue_text(d: dict) -> str:
    """«1 234 filas · 2.1 MB · desde 10:41» con la cola en disco; si no, las filas pendientes."""
    if "queued_rows" not in d:
        return "—" if d.get("pending") is None else str(d["pending"])
    rows = d["queued_rows"]
    if not rows:
        return "0"
    from features.transmission_queue.domain.volume import human
    text = f"{rows:,} filas · {human(d['queued_bytes'])}".replace(",", " ")
    if d.get("oldest"):
        text += f" · desde {d['oldest'][11:16]}"
    return text


class SourcesPanel(QWidget):
    def __init__(self, controller: Wits0Controller) -> None:
        super().__init__()
        self.c = controller
        self._states: Dict[str, str] = {}
        self._paused = False
        self._build()
        self._reload()
        c = self.c
        c.sources_changed.connect(self._reload)
        c.raw.connect(self._on_raw)
        c.frame.connect(self._on_frame)
        c.status.connect(self._on_status)
        c.running_changed.connect(lambda n, r: (self._update_item(n), self._update_buttons()))
        c.send_state.connect(self._on_send_state)
        c.metrics.connect(self._on_metrics)
        c.error.connect(self._on_error)

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        title = QLabel("Fuentes WITS0")
        title.setObjectName("Title")
        root.addWidget(title)
        hint = QLabel("Recibe datos WITS nivel 0 por TCP, UDP o puerto serie. Con un perfil de mapeo y la conexión "
                      "del panel Servidor WMLS, los envía a un log del servidor.")
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        root.addWidget(hint)

        split = QSplitter(Qt.Orientation.Horizontal)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        self.sources = QListWidget()
        self.sources.setWordWrap(True)
        self.sources.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.sources.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        lv.addWidget(self.sources, 1)
        row = QHBoxLayout()
        self.new_btn = QPushButton("Nueva fuente")
        self.new_btn.setToolTip("Agregar una fuente WITS0 (Ctrl+N)")
        self.new_btn.setObjectName("Primary")
        self.edit_btn = QPushButton("Editar")
        self.delete_btn = QPushButton("Eliminar")
        self.delete_btn.setObjectName("Danger")
        for b in (self.new_btn, self.edit_btn, self.delete_btn):
            row.addWidget(b)
        lv.addLayout(row)
        split.addWidget(left)

        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        head = QHBoxLayout()
        self.source_title = QLabel("Selecciona o crea una fuente")
        self.source_title.setObjectName("Subtitle")
        self.badge = QLabel("Detenida")
        self.badge.setObjectName("Badge")
        self.badge.setProperty("state", "idle")
        self.start_btn = QPushButton("Iniciar")
        self.start_btn.setObjectName("Primary")
        self.stop_btn = QPushButton("Detener")
        head.addWidget(self.source_title, 1)
        head.addWidget(self.badge)
        head.addWidget(self.start_btn)
        head.addWidget(self.stop_btn)
        rv.addLayout(head)
        self.send_status = QLabel()
        self.send_status.setObjectName("Muted")
        self.send_status.setWordWrap(True)
        rv.addWidget(self.send_status)
        self.clock_hint = QLabel()
        self.clock_hint.setObjectName("Muted")
        self.clock_hint.setWordWrap(True)
        self.clock_hint.hide()
        rv.addWidget(self.clock_hint)
        self.metrics_label = QLabel()
        self.metrics_label.setObjectName("Mono")
        self.metrics_label.hide()
        rv.addWidget(self.metrics_label)
        self.message = QLabel()
        self.message.setObjectName("Error")
        self.message.setWordWrap(True)
        self.message.hide()
        rv.addWidget(self.message)

        dhead = QHBoxLayout()
        self.dest_title = QLabel("Destinos")
        self.dest_title.setObjectName("SectionTitle")
        dhead.addWidget(self.dest_title)
        dhead.addStretch(1)
        self.retry_btn = QPushButton("Reintentar")
        self.retry_btn.setToolTip("Reanuda el destino seleccionado después de corregir el problema.")
        self.password_btn = QPushButton("Contraseña…")
        self.password_btn.setToolTip("Escribe la contraseña del servidor del destino seleccionado.")
        self.set_aside_btn = QPushButton("Apartar y continuar")
        self.set_aside_btn.setToolTip("Pasa el lote rechazado a cuarentena y sigue enviando lo demás.")
        self.discard_btn = QPushButton("Descartar lote…")
        self.discard_btn.setObjectName("Danger")
        self.discard_btn.setToolTip("Borra de la cola el lote rechazado. Queda registrado en Auditoría.")
        # Barra propia (no en la fila del título): solo aparece ante un rechazo de datos del destino elegido.
        self.rejection_bar = QFrame()
        self.rejection_bar.setObjectName("Message")
        self.rejection_bar.setProperty("kind", "error")
        rb = QHBoxLayout(self.rejection_bar)
        rb.setContentsMargins(10, 6, 6, 6)
        self.rejection_text = QLabel()
        self.rejection_text.setWordWrap(True)
        rb.addWidget(self.rejection_text, 1)
        rb.addWidget(self.set_aside_btn)
        rb.addWidget(self.discard_btn)
        self.rejection_bar.hide()
        dhead.addWidget(self.retry_btn)
        dhead.addWidget(self.password_btn)
        rv.addLayout(dhead)
        self.dest_table = QTableWidget(0, len(_DEST_COLUMNS))
        self.dest_table.setHorizontalHeaderLabels(_DEST_COLUMNS)
        self.dest_table.verticalHeader().hide()
        self.dest_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.dest_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.dest_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        dh = self.dest_table.horizontalHeader()
        dh.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        dh.setSectionResizeMode(len(_DEST_COLUMNS) - 1, QHeaderView.ResizeMode.Stretch)
        self.dest_table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)  # letra grande: se desplaza, no se oculta
        self.dest_table.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.dest_table.setMaximumHeight(150)
        rv.addWidget(self.rejection_bar)
        rv.addWidget(self.dest_table)

        tabs = QTabWidget()
        self.frame_table = QTableWidget(0, 4)
        self.frame_table.setHorizontalHeaderLabels(["Código", "Mnemónico", "Valor", "Tendencia"])
        for col in (0, 1, 2):
            self.frame_table.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        self.frame_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.frame_table.horizontalHeaderItem(3).setToolTip(f"Últimos {MAX_POINTS} valores de cada código.")
        self.trend = TrendHistory()
        self.frame_table.setItemDelegateForColumn(3, SparklineDelegate(self.frame_table))
        self.frame_table.verticalHeader().hide()
        self.frame_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        tabs.addTab(self.frame_table, "Última trama")
        console_box = QWidget()
        cv = QVBoxLayout(console_box)
        cv.setContentsMargins(0, 6, 0, 0)
        self.console = QPlainTextEdit()
        self.console.setReadOnly(True)
        self.console.setMaximumBlockCount(CONSOLE_LINES)
        self.console.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        cbar = QHBoxLayout()
        self.pause_btn = QPushButton("Pausar consola")
        self.clear_btn = QPushButton("Limpiar")
        self.export_btn = QPushButton("Exportar TXT…")
        self.export_btn.setToolTip("Guarda la consola en un archivo de texto (útil para soporte).")
        self.inject_btn = QPushButton("Inyectar trama de prueba")
        self.inject_btn.setToolTip("Muestra una trama de prueba en la consola y la tabla. No se envía al servidor.")
        cbar.addWidget(self.pause_btn)
        cbar.addWidget(self.clear_btn)
        cbar.addWidget(self.export_btn)
        cbar.addWidget(self.inject_btn)
        cbar.addStretch(1)
        cv.addLayout(cbar)
        cv.addWidget(self.console, 1)
        tabs.addTab(console_box, "Consola")
        rv.addWidget(tabs, 1)
        self.empty_state = QLabel("Aún no hay fuentes.\nUsa «Nueva fuente» para recibir datos WITS0 por TCP, "
                                  "UDP o puerto serie y, con un perfil de mapeo, enviarlos a un log del servidor.")
        self.empty_state.setObjectName("EmptyState")
        self.empty_state.setWordWrap(True)
        self.empty_state.setAlignment(Qt.AlignmentFlag.AlignCenter)
        holder = QWidget()
        hv = QVBoxLayout(holder)
        hv.setContentsMargins(0, 0, 0, 0)
        hv.addWidget(right, 1)
        hv.addWidget(self.empty_state, 1)
        self.detail = right
        split.addWidget(holder)
        split.setSizes([280, 880])
        root.addWidget(split, 1)

        self.sources.currentRowChanged.connect(lambda _: self._selected_changed())
        self.new_btn.clicked.connect(self._new)
        self.edit_btn.clicked.connect(self._edit)
        self.delete_btn.clicked.connect(self._delete)
        self.start_btn.clicked.connect(self._start)
        self.stop_btn.clicked.connect(self._stop)
        self.pause_btn.clicked.connect(self._toggle_pause)
        self.clear_btn.clicked.connect(self.console.clear)
        self.retry_btn.clicked.connect(self._retry_destination)
        self.export_btn.clicked.connect(self._export_console)
        self.inject_btn.clicked.connect(lambda: self._selected() and self.c.inject_test_frame(self._selected()))
        self.password_btn.clicked.connect(self._ask_password)
        self.set_aside_btn.clicked.connect(self._set_aside)
        self.discard_btn.clicked.connect(self._discard_next)
        self.dest_table.itemSelectionChanged.connect(self._update_dest_actions)

    # ---- lista -------------------------------------------------------------

    def _selected(self) -> str:
        item = self.sources.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else ""

    def _reload(self) -> None:
        keep = self._selected()
        self.sources.blockSignals(True)
        self.sources.clear()
        for s in self.c.sources:
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, s.name)
            self.sources.addItem(item)
            self._update_item(s.name)
        self.sources.blockSignals(False)
        names = [s.name for s in self.c.sources]
        if names:
            self.sources.setCurrentRow(names.index(keep) if keep in names else 0)
        self._selected_changed()

    def _update_item(self, name: str) -> None:
        for i in range(self.sources.count()):
            item = self.sources.item(i)
            if item.data(Qt.ItemDataRole.UserRole) == name:
                cfg = self.c.source(name)
                state = "● " if self.c.is_running(name) else "○ "
                logs = [d.log for d in cfg.destinations] if cfg and cfg.profile_name else []
                mode = (f" → {logs[0]}" + (f" +{len(logs) - 1}" if len(logs) > 1 else "")) if logs else " (monitoreo)"
                queued = 0 if self.c.is_running(name) else self.c.queued(name)
                waiting = f"\n   Datos en cola: {queued:,} filas".replace(",", " ") if queued else ""
                item.setText(f"{state}{name}\n   {TRANSPORT_LABELS[cfg.kind] if cfg else ''}{mode}{waiting}")
                if cfg:
                    lines = [f"Perfil {cfg.profile_name}"] + [
                        f"→ {d.name}: log {d.log} (pozo {d.well}, wellbore {d.wellbore}) · {d.server_label()}"
                        for d in cfg.destinations] if cfg.profile_name else ["Solo monitoreo"]
                    item.setToolTip("\n".join([name, TRANSPORT_LABELS[cfg.kind], *lines]))

    def _selected_changed(self) -> None:
        name = self._selected()
        has_sources = bool(self.c.sources)
        self.empty_state.setVisible(not has_sources)
        self.detail.setVisible(has_sources)
        self.badge.setVisible(bool(name))
        self.source_title.setText(name or "Selecciona o crea una fuente")
        self.frame_table.setRowCount(0)
        self.message.hide()
        self.clock_hint.hide()
        self._set_badge(self._states.get(name, "stopped") if self.c.is_running(name) else "stopped")
        if not self.c.is_running(name):
            self.send_status.setText(self._idle_text(name))
            self._show_destinations(None)
            self.metrics_label.hide()
        self._update_buttons()

    def _idle_text(self, name: str) -> str:
        cfg = self.c.source(name)
        if not cfg:
            return ""
        if not cfg.profile_name or not cfg.destinations:
            return "Solo monitoreo: no tiene perfil de mapeo ni destinos."
        n = len(cfg.destinations)
        what = f"{n} destinos" if n > 1 else f"el log {cfg.destinations[0].log}"
        if all(d.use_panel_connection for d in cfg.destinations) and not self.c.wmls.is_connected:
            return f"Enviará a {what} cuando haya conexión en el panel Servidor WMLS; " \
                   "si la inicias ahora, solo monitorea."
        return f"Lista para enviar a {what} con el perfil {cfg.profile_name}."

    def _update_buttons(self) -> None:
        name = self._selected()
        running = self.c.is_running(name)
        self.start_btn.setEnabled(bool(name) and not running)
        self.stop_btn.setEnabled(running)
        self.edit_btn.setEnabled(bool(name) and not running)
        self.delete_btn.setEnabled(bool(name) and not running)

    def _set_badge(self, state: str) -> None:
        text, kind = _STATE_TEXT.get(state, (state, "idle"))
        self.badge.setText(text)
        self.badge.setProperty("state", kind)
        self.badge.style().unpolish(self.badge)
        self.badge.style().polish(self.badge)

    # ---- acciones ----------------------------------------------------------

    def _dialog(self, cfg: Optional[SourceConfig] = None) -> Optional[SourceConfig]:
        dlg = SourceDialog(self, [p.name for p in self.c.profiles], cfg, [s.name for s in self.c.sources],
                           gate=self.c.gate, profile_lookup=self.c.profile,
                           has_password=lambda d: bool(self.c.password_for(d)), tester=self.c.test_destination,
                           link_tester=self.c.test_link, port_lister=serial_ports,
                           serial_detector=self.c.detect_serial,
                           queued=lambda d: self.c.queued(cfg.name, d.name) if cfg else 0,
                           connection_only=True)
        if not dlg.exec():
            return None
        for dest in dlg.discarded:
            self.c.discard_queue(cfg.name, dest.name)
        for dest, pwd, remember in dlg.pending_passwords.values():
            self.c.set_password(dest, pwd, remember)
        return dlg.config()

    def _new(self) -> None:
        cfg = self._dialog()
        if cfg:
            self.c.save_source(cfg)

    def _edit(self) -> None:
        old = self.c.source(self._selected())
        cfg = self._dialog(old) if old else None
        if cfg:
            self.c.save_source(cfg, previous_name=old.name)

    def _delete(self) -> None:
        name = self._selected()
        if not name:
            return
        queued = self.c.queued(name)
        text = f"¿Eliminar la fuente «{name}»?"
        if queued:
            text += (f"\n\nTiene {queued:,} filas en cola sin enviar; se descartarán y quedará registrado en "
                     "Auditoría.").replace(",", " ")
        if QMessageBox.question(self, "Eliminar fuente", text) == QMessageBox.StandardButton.Yes:
            if queued:
                self.c.discard_queue(name)
            self.c.delete_source(name)

    def _start(self) -> None:
        name = self._selected()
        self.message.hide()
        if name:
            self._set_badge("connecting")
            self.c.start(name)
            self._update_buttons()

    def _stop(self) -> None:
        self.c.stop(self._selected())
        self._update_buttons()

    def _toggle_pause(self) -> None:
        self._paused = not self._paused
        self.pause_btn.setText("Reanudar consola" if self._paused else "Pausar consola")

    # ---- eventos de la fuente ------------------------------------------------

    def _on_raw(self, name: str, text: str) -> None:
        if name == self._selected() and not self._paused:
            self.console.appendPlainText(text.replace("\r", "").rstrip("\n"))

    def _on_frame(self, name: str, frame: dict) -> None:
        self.trend.add(name, frame)  # el historial se lleva para todas las fuentes
        if name != self._selected():
            return
        cfg = self.c.source(name)
        profile = self.c.profile(cfg.profile_name) if cfg else None
        names = {}
        if profile:
            names = {c.code: c.mnemonic for c in profile.active()}
            names[profile.index_code] = profile.index_mnemonic
        self._show_clock(profile, frame)
        self.frame_table.setRowCount(len(frame))
        for r, code in enumerate(sorted(frame)):
            mapped = names.get(code)
            cells = [code, mapped or "(sin mapear)", frame[code]]
            for c, v in enumerate(cells):
                item = QTableWidgetItem(v)
                if not mapped and c == 1:
                    item.setForeground(self.palette().placeholderText())
                self.frame_table.setItem(r, c, item)
            trend = QTableWidgetItem()
            trend.setData(Qt.ItemDataRole.UserRole, self.trend.values(name, code))
            trend.setToolTip(self.trend.summary(name, code))
            self.frame_table.setItem(r, 3, trend)

    def _show_clock(self, profile, frame: dict) -> None:
        check = clock_check(profile, frame, datetime.now(timezone.utc)) if profile else None
        if check is None:
            self.clock_hint.hide()
            return
        sign = "+" if check.skew_seconds >= 0 else "−"
        h, rem = divmod(abs(check.skew_seconds), 3600)
        text = (f"Hora de la trama: {check.frame_time} · diferencia con este equipo: "
                f"{sign}{h} h {rem // 60} min {rem % 60} s.")
        if check.looks_like_zone_offset:
            self.clock_hint.setObjectName("Warning")
            text += (" La diferencia es casi de horas exactas: el equipo de campo probablemente usa otra zona. "
                     "Revisa «Zona de fecha y hora» en el perfil de mapeo.")
        else:
            self.clock_hint.setObjectName("Muted")
        self.clock_hint.style().unpolish(self.clock_hint)
        self.clock_hint.style().polish(self.clock_hint)
        self.clock_hint.setText(text)
        self.clock_hint.show()

    def _on_status(self, name: str, state: str, detail: str) -> None:
        self._states[name] = state
        if name == self._selected():
            self._set_badge(state)
            if state == "error":
                self._on_error(name, detail)

    # ---- destinos en ejecución ---------------------------------------------------

    def _show_destinations(self, live: Optional[List[dict]]) -> None:
        """live: estados del controlador; None muestra los destinos configurados (fuente detenida)."""
        cfg = self.c.source(self._selected())
        rows = live if live is not None else [
            {"name": d.name, "server": d.server_label(), "log": d.log, "state": "stopped" if d.enabled else "paused",
             "message": "", "sent_rows": None, "pending": None, "errors": None, "latency_ms": None, "last_index": "",
             **self._stored_queue(cfg.name, d)}
            for d in (cfg.destinations if cfg and cfg.profile_name else [])]
        keep = self.dest_table.currentRow()
        self.dest_table.setRowCount(len(rows))
        for r, d in enumerate(rows):
            text, color = _DEST_STATE.get(d["state"], (d["state"], ""))
            if d["state"] == "ready" and d["pending"]:
                text = "Enviando"
            dash = lambda v: "—" if v is None else str(v)  # noqa: E731
            cells = [d["name"], text, dash(d["sent_rows"]), _queue_text(d), dash(d["errors"]),
                     "—" if d["latency_ms"] is None else f"{d['latency_ms']} ms", d["last_index"] or "—",
                     d["log"], d["server"]]
            for c, v in enumerate(cells):
                item = QTableWidgetItem(v)
                if c == len(cells) - 1:
                    item.setToolTip(v)
                if c == 3 and d.get("quarantined") or c == 3 and d.get("refused"):
                    tips = []
                    if d.get("quarantined"):
                        tips.append(f"{d['quarantined']} filas en cuarentena")
                    if d.get("refused"):
                        tips.append(f"{d['refused']} filas no guardadas por falta de espacio en disco")
                    item.setToolTip(" · ".join(tips))
                    item.setForeground(QColor(self._palette().warning_text))
                if c == 1:
                    item.setToolTip(d["message"] or v)
                    item.setData(Qt.ItemDataRole.UserRole, d["state"])
                    if color:
                        item.setForeground(QColor(getattr(self._palette(), color)))
                self.dest_table.setItem(r, c, item)
        self.dest_title.setText(f"Destinos ({len(rows)})" if rows else "Destinos")
        for widget in (self.dest_table, self.dest_title, self.retry_btn, self.password_btn):
            widget.setVisible(bool(rows))
        if 0 <= keep < len(rows):
            self.dest_table.selectRow(keep)
        self._update_dest_actions()

    @staticmethod
    def _palette():
        from PySide6.QtWidgets import QApplication

        from ui.styles.tokens import palette_named
        return palette_named(QApplication.instance().property("theme_name") or "dark")

    def _current_destination(self) -> Optional[Destination]:
        cfg = self.c.source(self._selected())
        row = self.dest_table.currentRow()
        if not cfg or row < 0 or row >= len(cfg.destinations):
            return None
        return cfg.destinations[row]

    def _update_dest_actions(self) -> None:
        dest = self._current_destination()
        item = self.dest_table.item(self.dest_table.currentRow(), 1) if dest else None
        state = item.data(Qt.ItemDataRole.UserRole) if item else ""
        running = self.c.is_running(self._selected())
        self.retry_btn.setEnabled(running and state in ("auth", "data_error", "waiting"))
        rejected = running and state == "data_error"
        if rejected:
            self.rejection_text.setText(f"«{dest.name}»: el servidor rechazó un lote. {item.toolTip()}")
        self.rejection_bar.setVisible(rejected)
        for b in (self.set_aside_btn, self.discard_btn):
            b.setEnabled(rejected)
        self.password_btn.setEnabled(dest is not None and not dest.use_panel_connection)

    def _stored_queue(self, source: str, dest: Destination) -> dict:
        """Lo que espera en disco para un destino de una fuente detenida."""
        spool = getattr(self.c, "spool", None)
        if spool is None:
            return {}
        q = spool.summary(self.c.queue_key(source, dest))
        return {"queued_rows": q.rows, "queued_bytes": q.bytes, "oldest": q.oldest,
                "quarantined": q.quarantined_rows, "refused": 0}

    def dest_column(self, name: str) -> int:
        return _DEST_COLUMNS.index(name)

    def _set_aside(self) -> None:
        dest = self._current_destination()
        if dest:
            self.c.set_aside(self._selected(), dest.name)

    def _discard_next(self) -> None:
        dest = self._current_destination()
        if dest and QMessageBox.question(
                self, "Descartar lote",
                f"¿Descartar el lote rechazado de «{dest.name}»? Esas filas no se enviarán y quedará "
                "registrado en Auditoría.") == QMessageBox.StandardButton.Yes:
            self.c.discard_next(self._selected(), dest.name)

    def _retry_destination(self) -> None:
        dest = self._current_destination()
        if dest:
            self.c.retry_destination(self._selected(), dest.name)

    def _ask_password(self) -> None:
        dest = self._current_destination()
        if dest is None:
            return
        dlg = PasswordDialog(self, dest)
        if dlg.exec():
            self.c.set_password(dest, dlg.password.text(), dlg.remember.isChecked())
            if self.c.is_running(self._selected()):
                self.c.retry_destination(self._selected(), dest.name)

    def _on_metrics(self, name: str, m: dict) -> None:
        if name != self._selected():
            return
        age = m["last_age_s"]
        parts = [f"{m['frames']} trama{'s' if m['frames'] != 1 else ''}", f"{m['fps']:.1f}/s", f"{m['kbps']:.2f} KB/s",
                 "sin tramas aún" if age is None else f"última hace {age:g} s"]
        text = " · ".join(parts)
        if m["silent"]:
            text = f"⚠ La fuente dejó de enviar tramas hace {age:g} s · " + text
        self.metrics_label.setObjectName("Warning" if m["silent"] else "Mono")
        self.metrics_label.style().unpolish(self.metrics_label)
        self.metrics_label.style().polish(self.metrics_label)
        self.metrics_label.setText(text)
        self.metrics_label.show()

    def export_console(self, path) -> int:
        """Escribe la consola con un encabezado; devuelve los caracteres escritos."""
        cfg = self.c.source(self._selected())
        now = datetime.now(timezone.utc)
        header = (f"Consola WITS0 · {cfg.name if cfg else ''} · "
                  f"{TRANSPORT_LABELS[cfg.kind] if cfg else ''}\n"
                  f"Exportada: {now:%Y-%m-%d %H:%M:%S} UTC ({now.astimezone():%Y-%m-%d %H:%M:%S} hora local)\n"
                  + "-" * 60 + "\n")
        text = header + self.console.toPlainText() + "\n"
        Path(path).write_text(text, encoding="utf-8")
        return len(text)

    def _export_console(self) -> None:
        name = self._selected() or "consola"
        safe = "".join(ch if ch.isalnum() or ch in " ._-" else "_" for ch in name)
        path, _ = QFileDialog.getSaveFileName(self, "Exportar consola",
                                              f"{safe} {datetime.now():%Y-%m-%d %H%M}.txt", "Texto (*.txt)")
        if path:
            self.export_console(path)

    def _on_send_state(self, name: str, s: dict) -> None:
        if name != self._selected():
            return
        self._show_destinations(s.get("destinations") or None)
        if s["mode"] == "monitor":
            self.send_status.setText("Solo monitoreo: no se envía nada al servidor (sin perfil, destinos o conexión).")
            return
        dests = s.get("destinations") or []
        if len(dests) > 1:
            total = sum(d["sent_rows"] for d in dests)
            stuck = [d["name"] for d in dests if d["state"] in ("auth", "data_error", "waiting")]
            frames = "1 trama recibida" if s["frames"] == 1 else f"{s['frames']} tramas recibidas"
            text = f"{frames} · {len(dests)} destinos · {total} filas enviadas en total"
            self.send_status.setText(text + (f" · revisar: {', '.join(stuck)}." if stuck else "."))
            self.message.hide()
            return
        parts = [f"{s['sent_rows']} filas enviadas a {s['log']}", f"{s['pending'] + s['queued']} en cola"]
        if s["out_of_order"]:
            parts.append(f"{s['out_of_order']} fuera de orden descartadas")
        if s["without_index"]:
            parts.append(f"{s['without_index']} sin índice")
        if s["last_index"]:
            parts.append(f"último índice {s['last_index']}")
        self.send_status.setText(" · ".join(parts) + ".")
        if s["last_error"]:
            self.message.setText(f"Último envío falló; se reintentará: {s['last_error']}")
            self.message.show()
        else:
            self.message.hide()

    def _on_error(self, name: str, message: str) -> None:
        if name == self._selected():
            self.message.setText(message)
            self.message.show()
            self._update_buttons()
