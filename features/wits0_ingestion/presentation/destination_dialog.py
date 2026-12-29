"""Diálogo de un destino de envío: servidor, log destino, canales y desplazamiento de profundidad."""
from typing import Callable, Optional, Sequence

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractSpinBox, QButtonGroup, QCheckBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QGroupBox,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton, QRadioButton, QVBoxLayout, QWidget,
)

from features.channel_mapping.domain.mapping import MappingProfile
from features.wits0_ingestion.domain.destinations import Destination
from ui.password import add_reveal


class DestinationDialog(QDialog):
    """
    has_password: ya hay contraseña guardada para ese servidor y usuario (no se muestra).
    tester(destino, contraseña | None): lanza la prueba de conexión; el resultado llega a show_test_result().
    """

    def __init__(self, parent: Optional[QWidget], profile: Optional[MappingProfile],
                 destination: Optional[Destination] = None, existing_names: Sequence[str] = (),
                 has_password: bool = False,
                 tester: Optional[Callable[[Destination, Optional[str]], None]] = None) -> None:
        super().__init__(parent)
        self.profile = profile
        self._original = destination.name if destination else ""
        self._existing = set(existing_names) - {self._original}
        self._has_password = has_password
        self._tester = tester
        d = destination or Destination("")
        self.setWindowTitle("Editar destino" if destination else "Nuevo destino")
        self.setMinimumWidth(560)
        root = QVBoxLayout(self)

        top = QFormLayout()
        self.name = QLineEdit(d.name)
        self.name.setPlaceholderText("Por ejemplo: Principal, Respaldo, Interno")
        self.enabled = QCheckBox("Enviar a este destino")
        self.enabled.setChecked(d.enabled)
        self.enabled.setToolTip("Desmárcalo para pausar este destino sin quitarlo.")
        top.addRow("Nombre", self.name)
        top.addRow("", self.enabled)
        root.addLayout(top)

        server = QGroupBox("Servidor")
        sv = QVBoxLayout(server)
        self.panel_radio = QRadioButton("Usar la conexión del panel Servidor WMLS")
        self.other_radio = QRadioButton("Otro servidor")
        group = QButtonGroup(self)
        group.addButton(self.panel_radio)
        group.addButton(self.other_radio)
        (self.panel_radio if d.use_panel_connection else self.other_radio).setChecked(True)
        sv.addWidget(self.panel_radio)
        sv.addWidget(self.other_radio)
        self.server_form = QFormLayout()
        self.url = QLineEdit(d.url)
        self.url.setPlaceholderText("https://servidor/witsml")
        self.user = QLineEdit(d.user)
        self.user.setPlaceholderText("Cuenta de servicio")
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        add_reveal(self.password)
        self.password.setPlaceholderText("Contraseña guardada (escribe otra para cambiarla)" if has_password
                                         else "Contraseña")
        self.remember = QCheckBox("Guardar la contraseña cifrada en este equipo")
        self.remember.setChecked(True)
        self.remember.setToolTip("Se cifra con Windows (DPAPI) para tu usuario. Si no la guardas, "
                                 "se pedirá cada vez que abras la aplicación.")
        self.server_form.addRow("URL", self.url)
        self.server_form.addRow("Usuario", self.user)
        self.server_form.addRow("Contraseña", self.password)
        self.server_form.addRow("", self.remember)
        sv.addLayout(self.server_form)
        root.addWidget(server)

        target = QGroupBox("Log destino")
        tf = QFormLayout(target)
        self.well, self.wellbore = QLineEdit(d.well), QLineEdit(d.wellbore)
        self.log, self.log_name = QLineEdit(d.log), QLineEdit(d.log_name)
        for w, ph in ((self.well, "UID del pozo"), (self.wellbore, "UID del wellbore"),
                      (self.log, "UID del log; se crea si no existe"), (self.log_name, "Nombre del log al crearlo")):
            w.setPlaceholderText(ph)
        tf.addRow("Pozo", self.well)
        tf.addRow("Wellbore", self.wellbore)
        tf.addRow("Log", self.log)
        tf.addRow("Nombre del log", self.log_name)
        self.depth_offset = QDoubleSpinBox()
        self.depth_offset.setRange(-100000, 100000)
        self.depth_offset.setDecimals(3)
        self.depth_offset.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.depth_offset.setValue(d.depth_offset)
        unit = profile.index_unit if profile and not profile.is_time else ""
        self.depth_offset.setSuffix(f" {unit}" if unit else "")
        self.depth_offset.setToolTip("Se suma a la profundidad antes de enviar a este destino "
                                     "(por ejemplo, otra referencia de elevación).")
        tf.addRow("Desplazamiento de profundidad", self.depth_offset)
        self.target_form = tf
        root.addWidget(target)

        chans = QGroupBox("Canales")
        cv = QVBoxLayout(chans)
        self.all_channels = QRadioButton("Todos los del perfil")
        self.some_channels = QRadioButton("Solo estos")
        cgroup = QButtonGroup(self)
        cgroup.addButton(self.all_channels)
        cgroup.addButton(self.some_channels)
        (self.some_channels if d.channels else self.all_channels).setChecked(True)
        row = QHBoxLayout()
        row.addWidget(self.all_channels)
        row.addWidget(self.some_channels)
        row.addStretch(1)
        cv.addLayout(row)
        self.channel_list = QListWidget()
        self.channel_list.setMaximumHeight(150)
        for c in profile.channels if profile else []:
            item = QListWidgetItem(f"{c.mnemonic}  ({c.code}{', ' + c.unit if c.unit else ''})")
            item.setData(Qt.ItemDataRole.UserRole, c.mnemonic)
            item.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            item.setCheckState(Qt.CheckState.Checked if c.mnemonic in d.channels else Qt.CheckState.Unchecked)
            self.channel_list.addItem(item)
        cv.addWidget(self.channel_list)
        root.addWidget(chans)

        self.test_result = QLabel()
        self.test_result.setWordWrap(True)
        self.test_result.hide()
        root.addWidget(self.test_result)
        self.errors = QLabel()
        self.errors.setObjectName("Error")
        self.errors.setWordWrap(True)
        root.addWidget(self.errors)
        bar = QHBoxLayout()
        self.test_btn = QPushButton("Probar")
        self.test_btn.setToolTip("Comprueba la conexión, la cuenta y que el pozo y el wellbore existan.")
        self.test_btn.setVisible(tester is not None)
        bar.addWidget(self.test_btn)
        bar.addStretch(1)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        self.save_button().setText("Guardar")
        self.save_button().setObjectName("Primary")
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        bar.addWidget(self.buttons)
        root.addLayout(bar)

        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.test_btn.clicked.connect(self._test)
        for w in (self.name, self.url, self.user, self.password, self.well, self.wellbore, self.log):
            w.textChanged.connect(self._validate)
        for w in (self.panel_radio, self.other_radio, self.all_channels, self.some_channels):
            w.toggled.connect(self._validate)
        self.channel_list.itemChanged.connect(self._validate)
        self.depth_offset.valueChanged.connect(self._validate)
        for form in self.findChildren(QFormLayout):  # etiqueta y campo no se pegan
            form.setHorizontalSpacing(12)
        self._validate()

    def save_button(self):
        return self.buttons.button(QDialogButtonBox.StandardButton.Save)

    def _chosen_channels(self):
        if self.all_channels.isChecked():
            return []
        return [self.channel_list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.channel_list.count())
                if self.channel_list.item(i).checkState() == Qt.CheckState.Checked]

    def destination(self) -> Destination:
        other = self.other_radio.isChecked()
        return Destination(
            name=self.name.text().strip(), use_panel_connection=not other,
            url=self.url.text().strip() if other else "", user=self.user.text().strip() if other else "",
            well=self.well.text().strip(), wellbore=self.wellbore.text().strip(), log=self.log.text().strip(),
            log_name=self.log_name.text().strip(), channels=self._chosen_channels(),
            depth_offset=self.depth_offset.value(), enabled=self.enabled.isChecked())

    def password_text(self) -> Optional[str]:
        """La contraseña escrita, o None si se conserva la guardada (o usa la conexión del panel)."""
        if self.panel_radio.isChecked():
            return None
        return self.password.text() or None

    def _validate(self) -> None:
        other = self.other_radio.isChecked()
        for w in (self.url, self.user, self.password, self.remember):
            self.server_form.setRowVisible(w, other)
        self.channel_list.setEnabled(self.some_channels.isChecked())
        self.target_form.setRowVisible(self.depth_offset, bool(self.profile) and not self.profile.is_time)
        dest = self.destination()
        errors = dest.errors(self.profile)
        if dest.name in self._existing:
            errors.insert(0, f"Ya existe un destino llamado «{dest.name}».")
        if other and not self.password.text() and not self._has_password:
            errors.append("Escribe la contraseña de la cuenta de servicio.")
        if self.some_channels.isChecked() and not dest.channels:
            errors.append("Marca al menos un canal o elige «Todos los del perfil».")
        self.errors.setText("\n".join(f"• {e}" for e in errors))
        self.errors.setVisible(bool(errors))
        self.save_button().setEnabled(not errors)
        self.test_btn.setEnabled(bool(dest.well and dest.wellbore) and (not other or bool(dest.url and dest.user)))

    def _test(self) -> None:
        self.test_result.setObjectName("Muted")
        self.test_result.setText("Probando…")
        self.test_result.show()
        self.test_btn.setEnabled(False)
        self._tester(self.destination(), self.password_text())

    def show_test_result(self, ok: bool, message: str) -> None:
        self.test_result.setObjectName("Success" if ok else "Error")
        self.test_result.style().unpolish(self.test_result)
        self.test_result.style().polish(self.test_result)
        self.test_result.setText(("✓ " if ok else "✗ ") + message)
        self.test_result.show()
        self._validate()
