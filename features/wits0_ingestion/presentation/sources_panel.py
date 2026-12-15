"""Panel "Fuentes WITS0": fuentes de datos, consola en vivo y estado del envío."""
from dataclasses import replace
from typing import Callable, Dict, List, Optional, Tuple

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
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
from features.wits0_ingestion.domain.destinations import Destination
from features.wits0_ingestion.presentation.controller import Wits0Controller
from features.wits0_ingestion.presentation.destination_dialog import DestinationDialog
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
                 tester=None) -> None:
        super().__init__(parent)
        self.gate = gate or AllowAllGate()
        self._profile_lookup, self._has_password, self._tester = profile_lookup, has_password, tester
        self.setWindowTitle("Editar fuente" if config else "Nueva fuente WITS0")
        self.setMinimumWidth(520)
        self._original = config.name if config else ""
        self._existing = set(existing_names) - {self._original}
        cfg = config or SourceConfig("", TransportKind.TCP_CLIENT)
        root = QVBoxLayout(self)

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
        self.baudrate = QComboBox()
        self.baudrate.addItems([str(b) for b in BAUD_RATES])
        self.baudrate.setCurrentText(str(cfg.baudrate))
        self.framing = QComboBox()
        self.framing.addItems(["8N1", "7E1", "7O1", "8E1", "8O1", "8N2"])
        self.framing.setCurrentText(f"{cfg.bytesize}{cfg.parity}{cfg.stopbits}")
        f.addRow("Nombre", self.name)
        f.addRow("Transporte", self.kind)
        f.addRow("Dirección del equipo", self.host)
        f.addRow("Escuchar en", self.bind_host)
        f.addRow("Puerto", self.port)
        f.addRow("Puerto serie", self.serial_port)
        f.addRow("Velocidad", self.baudrate)
        f.addRow("Formato", self.framing)
        self.conn_form = f
        root.addWidget(conn)

        dest = QGroupBox("Envío al servidor (opcional)")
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
            serial_port=self.serial_port.text().strip(), baudrate=int(self.baudrate.currentText()),
            bytesize=int(fr[0]), parity=fr[1], stopbits=int(fr[2]),
            profile_name=self.profile.currentData() or "",
            destinations=list(self._destinations) if self.profile.currentData() else [])

    def _validate(self) -> None:
        kind = _KINDS[self.kind.currentIndex()]
        serial = kind == TransportKind.SERIAL
        for w in (self.serial_port, self.baudrate, self.framing):
            self.conn_form.setRowVisible(w, serial)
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
        if row >= 0:
            del self._destinations[row]
            self._refresh_destinations()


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
        rv.addWidget(self.dest_table)

        tabs = QTabWidget()
        self.frame_table = QTableWidget(0, 3)
        self.frame_table.setHorizontalHeaderLabels(["Código", "Mnemónico", "Valor"])
        for col in (0, 1):
            self.frame_table.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        self.frame_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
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
        cbar.addWidget(self.pause_btn)
        cbar.addWidget(self.clear_btn)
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
        self.password_btn.clicked.connect(self._ask_password)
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
                item.setText(f"{state}{name}\n   {TRANSPORT_LABELS[cfg.kind] if cfg else ''}{mode}")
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
                           has_password=lambda d: bool(self.c.password_for(d)), tester=self.c.test_destination)
        if not dlg.exec():
            return None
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
        if name and QMessageBox.question(self, "Eliminar fuente", f"¿Eliminar la fuente «{name}»?") \
                == QMessageBox.StandardButton.Yes:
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
             "message": "", "sent_rows": None, "pending": None, "errors": None, "latency_ms": None, "last_index": ""}
            for d in (cfg.destinations if cfg and cfg.profile_name else [])]
        keep = self.dest_table.currentRow()
        self.dest_table.setRowCount(len(rows))
        for r, d in enumerate(rows):
            text, color = _DEST_STATE.get(d["state"], (d["state"], ""))
            if d["state"] == "ready" and d["pending"]:
                text = "Enviando"
            dash = lambda v: "—" if v is None else str(v)  # noqa: E731
            cells = [d["name"], text, dash(d["sent_rows"]), dash(d["pending"]), dash(d["errors"]),
                     "—" if d["latency_ms"] is None else f"{d['latency_ms']} ms", d["last_index"] or "—",
                     d["log"], d["server"]]
            for c, v in enumerate(cells):
                item = QTableWidgetItem(v)
                if c == len(cells) - 1:
                    item.setToolTip(v)
                if c == 1:
                    item.setToolTip(d["message"] or v)
                    item.setData(Qt.ItemDataRole.UserRole, d["state"])
                    if color:
                        item.setForeground(QColor(getattr(self._palette(), color)))
                self.dest_table.setItem(r, c, item)
        self.dest_title.setText(f"Destinos ({len(rows)})" if rows else "Destinos")
        self.dest_table.setVisible(bool(rows))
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
        self.password_btn.setEnabled(dest is not None and not dest.use_panel_connection)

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

    def _on_send_state(self, name: str, s: dict) -> None:
        if name != self._selected():
            return
        self._show_destinations(s.get("destinations") or None)
        if s["mode"] == "monitor":
            self.send_status.setText(f"Solo monitoreo · {s['frames']} tramas recibidas.")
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
