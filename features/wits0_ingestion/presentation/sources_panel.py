"""Panel "Fuentes WITS0": fuentes de datos, consola en vivo y estado del envío."""
from dataclasses import replace
from typing import Dict, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractSpinBox,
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
from features.wits0_ingestion.presentation.controller import Wits0Controller
from shared.licensing import AllowAllGate, LicenseGate, Module, requirement_hint

_KINDS = list(TRANSPORT_LABELS)
_STATE_TEXT = {
    "connecting": ("Conectando…", "busy"), "connected": ("Recibiendo", "ok"), "listening": ("Esperando datos", "busy"),
    "reconnecting": ("Reconectando…", "busy"), "error": ("Error", "error"), "stopped": ("Detenida", "idle"),
}
CONSOLE_LINES = 2000


class SourceDialog(QDialog):
    def __init__(self, parent: Optional[QWidget], profiles, config: Optional[SourceConfig] = None,
                 existing_names=(), gate: Optional[LicenseGate] = None) -> None:
        super().__init__(parent)
        self.gate = gate or AllowAllGate()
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
        d = QFormLayout(dest)
        self.profile = QComboBox()
        self.profile.addItem("(solo monitorear)", "")
        for p in profiles:
            self.profile.addItem(p, p)
        self.profile.setCurrentIndex(max(0, self.profile.findData(cfg.profile_name)))
        self.target_well = QLineEdit(cfg.target_well)
        self.target_wellbore = QLineEdit(cfg.target_wellbore)
        self.target_log = QLineEdit(cfg.target_log)
        self.target_log_name = QLineEdit(cfg.target_log_name)
        for w, ph in ((self.target_well, "UID del pozo"), (self.target_wellbore, "UID del wellbore"),
                      (self.target_log, "UID del log; se crea si no existe"),
                      (self.target_log_name, "Nombre del log al crearlo")):
            w.setPlaceholderText(ph)
        d.addRow("Perfil de mapeo", self.profile)
        d.addRow("Pozo", self.target_well)
        d.addRow("Wellbore", self.target_wellbore)
        d.addRow("Log", self.target_log)
        d.addRow("Nombre del log", self.target_log_name)
        self.dest_form = d
        root.addWidget(dest)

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

        for w in (self.name, self.host, self.bind_host, self.serial_port, self.target_well,
                  self.target_wellbore, self.target_log):
            w.textChanged.connect(self._validate)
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
            profile_name=self.profile.currentData() or "", target_well=self.target_well.text().strip(),
            target_wellbore=self.target_wellbore.text().strip(), target_log=self.target_log.text().strip(),
            target_log_name=self.target_log_name.text().strip())

    def _validate(self) -> None:
        kind = _KINDS[self.kind.currentIndex()]
        serial = kind == TransportKind.SERIAL
        for w in (self.serial_port, self.baudrate, self.framing):
            self.conn_form.setRowVisible(w, serial)
        self.conn_form.setRowVisible(self.port, not serial)
        self.conn_form.setRowVisible(self.host, kind == TransportKind.TCP_CLIENT)
        self.conn_form.setRowVisible(self.bind_host, kind in (TransportKind.TCP_SERVER, TransportKind.UDP))
        sending = bool(self.profile.currentData())
        for w in (self.target_well, self.target_wellbore, self.target_log, self.target_log_name):
            self.dest_form.setRowVisible(w, sending)
        cfg = self.config()
        errors = cfg.errors()
        if cfg.name in self._existing:
            errors.append(f"Ya existe una fuente llamada «{cfg.name}».")
        if sending and not (cfg.target_well and cfg.target_wellbore and cfg.target_log):
            errors.append("Para enviar, indica pozo, wellbore y log destino (o elige «solo monitorear»).")
        self.errors.setText("\n".join(f"• {e}" for e in errors))
        self.errors.setVisible(bool(errors))
        self.save_button().setEnabled(not errors)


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
                mode = f" → {cfg.target_log}" if cfg and cfg.profile_name and cfg.target_log else " (monitoreo)"
                item.setText(f"{state}{name}\n   {TRANSPORT_LABELS[cfg.kind] if cfg else ''}{mode}")
                if cfg:
                    item.setToolTip(f"{name}\n{TRANSPORT_LABELS[cfg.kind]}"
                                    + (f"\nPerfil {cfg.profile_name} → log {cfg.target_log} "
                                       f"(pozo {cfg.target_well}, wellbore {cfg.target_wellbore})"
                                       if cfg.profile_name else "\nSolo monitoreo"))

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
        self._update_buttons()

    def _idle_text(self, name: str) -> str:
        cfg = self.c.source(name)
        if not cfg:
            return ""
        if not cfg.profile_name:
            return "Solo monitoreo: no tiene perfil de mapeo."
        if not self.c.wmls.is_connected:
            return f"Enviará al log {cfg.target_log} cuando haya conexión en el panel Servidor WMLS; " \
                   "si la inicias ahora, solo monitorea."
        return f"Lista para enviar al log {cfg.target_log} con el perfil {cfg.profile_name}."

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
                           gate=self.c.gate)
        return dlg.config() if dlg.exec() else None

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

    def _on_send_state(self, name: str, s: dict) -> None:
        if name != self._selected():
            return
        if s["mode"] == "monitor":
            self.send_status.setText(f"Solo monitoreo · {s['frames']} tramas recibidas.")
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
