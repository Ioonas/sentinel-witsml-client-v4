"""Editor de un destino de la transmisión: servidor del catálogo, ubicación elegida en el servidor y canales."""
from typing import List, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from features.wits0_ingestion.domain.destinations import Destination
from features.wits0_ingestion.domain.sources import SourceConfig

NEW_SERVER = "__nuevo__"
from ui.fit import fit_to_screen, scroll_body


class DestinationEditor(QDialog):
    def __init__(self, parent: Optional[QWidget], controller, source: SourceConfig,
                 dest: Optional[Destination] = None) -> None:
        super().__init__(parent)
        self.c, self.source, self.original = controller, source, dest
        self.profile = controller.profile(source.profile_name)
        d = dest or Destination(self.suggest_name(source), well="", wellbore="", log="")
        self._names = ("", "")  # nombres del pozo y del wellbore elegidos (solo para mostrar)
        self.setWindowTitle("Editar destino" if dest else "Nuevo destino")
        self.setMinimumWidth(560)
        # Con letra grande a 1280×720 no cabe: el contenido se desplaza y errores y botones quedan abajo.
        root, footer = scroll_body(self)

        top = QFormLayout()
        self.name = QLineEdit(d.name)
        self.name.setPlaceholderText("Ej. Principal, Respaldo, Cliente")
        self.enabled = QCheckBox("Activo")
        self.enabled.setChecked(d.enabled)
        top.addRow("Nombre", self.name)
        top.addRow("", self.enabled)
        root.addLayout(top)

        server = QGroupBox("Servidor")
        sf = QFormLayout(server)
        self.server_combo = QComboBox()
        self.server_combo.addItem("Conexión del panel Servidor WMLS", "")
        for s in controller.servers:
            self.server_combo.addItem(s.label(), s.name)
        self.server_combo.addItem("Nuevo servidor…", NEW_SERVER)
        current = ("" if d.use_panel_connection else d.server) if dest else self.suggest_server(controller)
        self.server_combo.setCurrentIndex(max(0, self.server_combo.findData(current)))
        self._last_server = self.server_combo.currentData()
        sf.addRow("Enviar a", self.server_combo)
        pw_box = QWidget()
        pw = QHBoxLayout(pw_box)
        pw.setContentsMargins(0, 0, 0, 0)
        self.password_state = QLabel()
        self.password_state.setObjectName("Muted")
        self.password_btn = QPushButton("Contraseña…")
        pw.addWidget(self.password_state, 1)
        pw.addWidget(self.password_btn)
        sf.addRow("Cuenta", pw_box)
        root.addWidget(server)

        where = QGroupBox("Pozo, wellbore y log")
        wf = QVBoxLayout(where)
        row = QHBoxLayout()
        self.location = QLabel()  # dos líneas cortas, sin ajuste: el diálogo se ensancha si hace falta
        self.pick_btn = QPushButton("Elegir en el servidor…")
        self.pick_btn.setObjectName("Primary")
        row.addWidget(self.location, 1)
        row.addWidget(self.pick_btn)
        wf.addLayout(row)
        self.show_uids = QCheckBox("Ver y editar los UID")
        wf.addWidget(self.show_uids)
        self.uid_box = QWidget()
        uf = QFormLayout(self.uid_box)
        uf.setContentsMargins(0, 0, 0, 0)
        self.well, self.wellbore = QLineEdit(d.well), QLineEdit(d.wellbore)
        self.log, self.log_name = QLineEdit(d.log), QLineEdit(d.log_name)
        for label, w in (("UID del pozo", self.well), ("UID del wellbore", self.wellbore),
                         ("UID del log", self.log), ("Nombre del log", self.log_name)):
            uf.addRow(label, w)
        self.uid_box.setVisible(False)
        wf.addWidget(self.uid_box)
        self.depth_offset = QDoubleSpinBox()
        self.depth_offset.setRange(-100000, 100000)
        self.depth_offset.setDecimals(3)
        self.depth_offset.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.depth_offset.setValue(d.depth_offset)
        unit = self.profile.index_unit if self.profile and not self.profile.is_time else ""
        self.depth_offset.setSuffix(f" {unit}" if unit else "")
        self.depth_offset.setToolTip("Se suma a la profundidad antes de enviar a este destino.")
        off = QFormLayout()
        off.addRow("Desplazamiento de profundidad", self.depth_offset)
        self.depth_offset.setEnabled(bool(self.profile and not self.profile.is_time))
        wf.addLayout(off)
        # Unidades propias: se crean desde «Cómo corregirlo» cuando el log del destino usa otra unidad.
        self._units = dict(d.units)
        self.units_row = QWidget()
        ur = QHBoxLayout(self.units_row)
        ur.setContentsMargins(0, 0, 0, 0)
        self.units_label = QLabel()
        self.units_label.setObjectName("Muted")
        self.units_label.setWordWrap(True)
        self.clear_units_btn = QPushButton("Quitar")
        self.clear_units_btn.setToolTip("Enviar estas curvas en la unidad del perfil")
        self.clear_units_btn.clicked.connect(self._clear_units)
        ur.addWidget(self.units_label, 1)
        ur.addWidget(self.clear_units_btn)
        wf.addWidget(self.units_row)
        self._show_units()
        root.addWidget(where)

        chans = QGroupBox("Canales")
        cf = QVBoxLayout(chans)
        self.inherit_channels = QRadioButton("Los de la transmisión")
        self.own_channels = QRadioButton("Solo estos para este destino")
        group = QButtonGroup(self)
        group.addButton(self.inherit_channels)
        group.addButton(self.own_channels)
        (self.own_channels if d.channels else self.inherit_channels).setChecked(True)
        crow = QHBoxLayout()
        crow.addWidget(self.inherit_channels)
        crow.addWidget(self.own_channels)
        crow.addStretch(1)
        cf.addLayout(crow)
        self.channel_list = QListWidget()
        self.channel_list.setMinimumHeight(130)
        self.channel_list.setMaximumHeight(180)
        for ch in (self.profile.active() if self.profile else []):
            item = QListWidgetItem(f"{ch.mnemonic}  ({ch.unit})  ·  {ch.code}")
            item.setData(Qt.ItemDataRole.UserRole, ch.mnemonic)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if ch.mnemonic in (d.channels or source.channels
                                                                       or [ch.mnemonic]) else Qt.CheckState.Unchecked)
            self.channel_list.addItem(item)
        cf.addWidget(self.channel_list)
        root.addWidget(chans)

        self.errors = QLabel()
        self.errors.setObjectName("Error")
        self.errors.setWordWrap(True)
        footer.addWidget(self.errors)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        self.save_btn = buttons.button(QDialogButtonBox.StandardButton.Save)
        self.save_btn.setText("Guardar")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        footer.addWidget(buttons)

        self.server_combo.currentIndexChanged.connect(self._server_changed)
        self.password_btn.clicked.connect(self._password)
        self.pick_btn.clicked.connect(self._pick)
        self.show_uids.toggled.connect(self.uid_box.setVisible)
        for w in (self.name, self.well, self.wellbore, self.log, self.log_name):
            w.textChanged.connect(self._validate)
        self.own_channels.toggled.connect(self._validate)
        self.channel_list.itemChanged.connect(self._validate)
        self._validate()
        fit_to_screen(self)

    # ---- servidor -----------------------------------------------------------------

    @staticmethod
    def suggest_name(source: SourceConfig) -> str:
        """Primer destino «Principal», segundo «Respaldo» (editables); después, sin propuesta."""
        names = {d.name for d in source.destinations}
        for name in ("Principal", "Respaldo"):
            if name not in names:
                return name if len(source.destinations) < 2 else ""
        return ""

    @staticmethod
    def suggest_server(controller) -> str:
        """El último servidor usado si sigue en el catálogo; si no, el único del catálogo cuando el panel
        no está conectado; si no, la conexión del panel."""
        names = [s.name for s in controller.servers]
        last = getattr(controller.config.settings, "last_server", "")
        if last in names:
            return last
        connected = getattr(controller.wmls, "is_connected", False)
        if len(names) == 1 and not connected:
            return names[0]
        return ""

    def _server(self):
        return self.c.server(self.server_combo.currentData() or "")

    def _server_changed(self) -> None:
        if self.server_combo.currentData() == NEW_SERVER:
            from features.settings.presentation.servers_group import ServerDialog
            dlg = ServerDialog(self)
            created = None
            if dlg.exec():
                try:
                    self.c.put_server(dlg.server())
                    dlg.apply_password(self.c)
                    created = dlg.server().name
                    self.server_combo.blockSignals(True)
                    self.server_combo.insertItem(self.server_combo.count() - 1, dlg.server().label(), created)
                    self.server_combo.blockSignals(False)
                except ValueError as exc:
                    self.errors.setText(str(exc))
            self.server_combo.setCurrentIndex(max(0, self.server_combo.findData(created or self._last_server)))
            return
        self._last_server = self.server_combo.currentData()
        self._validate()

    def _password(self) -> None:
        from features.wits0_ingestion.presentation.sources_panel import PasswordDialog
        server = self._server()
        if server is None:
            return
        dlg = PasswordDialog(self, server)
        if dlg.exec():
            self.c.set_password(server, dlg.password.text(), dlg.remember.isChecked())
            self._validate()

    # ---- ubicación ----------------------------------------------------------------

    def set_location(self, well: str, wellbore: str, log: str, log_name: str, name_well: str = "",
                     name_wellbore: str = "") -> None:
        self._names = (name_well, name_wellbore)
        for field, value in ((self.well, well), (self.wellbore, wellbore), (self.log, log),
                             (self.log_name, log_name)):
            field.setText(value)

    def _pick(self) -> None:
        from features.transmission.presentation.target_picker import TargetPicker
        picker = TargetPicker(self, self.c, self.server_combo.currentData() or "",
                              (self.well.text(), self.wellbore.text(), self.log.text()),
                              profile_name=self.source.profile_name)
        if picker.exec():
            self.set_location(*picker.selection())

    # ---- canales ------------------------------------------------------------------

    def check_only(self, mnemonics: List[str]) -> None:
        for i in range(self.channel_list.count()):
            item = self.channel_list.item(i)
            item.setCheckState(Qt.CheckState.Checked if item.data(Qt.ItemDataRole.UserRole) in mnemonics
                               else Qt.CheckState.Unchecked)

    def _checked(self) -> List[str]:
        return [self.channel_list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.channel_list.count())
                if self.channel_list.item(i).checkState() == Qt.CheckState.Checked]

    # ---- resultado ----------------------------------------------------------------

    def _show_units(self) -> None:
        text = ", ".join(f"{m} en {u}" for m, u in sorted(self._units.items()))
        self.units_label.setText(f"Unidades del log de este destino: {text}. Se convierten solo para él." if text else "")
        self.units_row.setVisible(bool(self._units))

    def _clear_units(self) -> None:
        self._units = {}
        self._show_units()
        self._validate()

    def destination(self) -> Destination:
        server = self._server()
        return Destination(
            self.name.text().strip(), use_panel_connection=server is None,
            url=server.url if server else "", user=server.user if server else "",
            well=self.well.text().strip(), wellbore=self.wellbore.text().strip(), log=self.log.text().strip(),
            log_name=self.log_name.text().strip(), channels=self._checked() if self.own_channels.isChecked() else [],
            depth_offset=self.depth_offset.value(), enabled=self.enabled.isChecked(),
            server=server.name if server else "", units=dict(self._units),
            review_log=self.original.review_log if self.original else True)

    def _validate(self) -> None:
        d = self.destination()
        self.channel_list.setEnabled(self.own_channels.isChecked())
        server = self._server()
        self.password_btn.setVisible(server is not None)
        if server is None:
            self.password_state.setText("Usa la cuenta con que está conectado el panel Servidor WMLS.")
        else:
            self.password_state.setText("Contraseña guardada" if self.c.password_for(server) else
                                        "Falta la contraseña de esta cuenta")
        names = self._names
        if d.well and d.wellbore and d.log:
            self.location.setText(" › ".join([names[0] or d.well, names[1] or d.wellbore, d.log_name or d.log])
                                  + f"\nUID: {d.well} / {d.wellbore} / {d.log}")
        else:
            self.location.setText("Sin elegir: usa «Elegir en el servidor…».")
        errors = d.errors(self.profile)
        pending = not (d.well or d.wellbore or d.log)
        if pending:  # aún sin elegir: se dice qué hacer, sin errores en rojo de UID que nadie escribió
            errors = [e for e in errors if "UID" not in e]
        others = [x.name for x in self.source.destinations if not self.original or x.name != self.original.name]
        if d.name and d.name in others:
            errors.insert(0, f"Ya hay un destino «{d.name}» en esta transmisión.")
        if self.own_channels.isChecked() and not d.channels:
            errors.append("Marca al menos un canal o usa «Los de la transmisión».")
        hint = "Elige pozo, wellbore y log con «Elegir en el servidor…» para poder guardar."
        self.errors.setText(" ".join(errors + ([hint] if pending else [])))
        self.errors.setObjectName("Error" if errors else "Muted")
        self.errors.style().unpolish(self.errors)
        self.errors.style().polish(self.errors)
        self.save_btn.setEnabled(not errors and not pending)

