"""Configuración › Servidores: catálogo de servidores de destino (URL, cuenta y contraseña cifrada)."""
from typing import Optional

from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from features.wits0_ingestion.domain.destinations import ServerConfig
from ui.tables import align_headers
from ui.icons import apply_icons, header_tips
from ui.password import add_reveal

COLUMNS = ["Nombre", "URL", "Usuario", "Lo usan"]


class ServerDialog(QDialog):
    def __init__(self, parent: Optional[QWidget], server: Optional[ServerConfig] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Editar servidor" if server else "Nuevo servidor")
        self.setMinimumWidth(480)
        root = QVBoxLayout(self)
        form = QFormLayout()
        self.name = QLineEdit(server.name if server else "")
        self.name.setPlaceholderText("Ej. Sentinel RT principal")
        self.url = QLineEdit(server.url if server else "")
        self.url.setPlaceholderText("https://servidor/witsml")
        self.user = QLineEdit(server.user if server else "")
        self.user.setPlaceholderText("Cuenta de servicio")
        form.addRow("Nombre", self.name)
        form.addRow("URL", self.url)
        form.addRow("Usuario", self.user)
        # La contraseña va aquí mismo (antes era otro diálogo): un paso menos al configurar.
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.password.setPlaceholderText("Sin cambios" if server else "Contraseña de la cuenta")
        add_reveal(self.password)
        form.addRow("Contraseña", self.password)
        self.remember = QCheckBox("Guardarla cifrada en este equipo")
        self.remember.setChecked(True)
        self.remember.setToolTip("Cifrada con DPAPI para la cuenta de Windows. Sin marcar, vale solo hasta cerrar la app.")
        form.addRow("", self.remember)
        root.addLayout(form)
        self.errors = QLabel()
        self.errors.setObjectName("Error")
        self.errors.setWordWrap(True)
        root.addWidget(self.errors)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Guardar")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        self.save_btn = buttons.button(QDialogButtonBox.StandardButton.Save)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        for w in (self.name, self.url, self.user):
            w.textChanged.connect(self._validate)
        self._validate()

    def server(self) -> ServerConfig:
        return ServerConfig(self.name.text().strip(), self.url.text().strip(), self.user.text().strip())

    def apply_password(self, controller) -> str:
        """Guarda la contraseña escrita (si hay). Devuelve un texto para el estado, o vacío."""
        if not self.password.text():
            return ""
        controller.set_password(self.server(), self.password.text(), self.remember.isChecked())
        return "Contraseña guardada." if self.remember.isChecked() else "Contraseña guardada solo para esta sesión."

    def _validate(self) -> None:
        errors = self.server().errors()
        self.errors.setText(" ".join(errors))
        self.save_btn.setEnabled(not errors)


class ServersGroup(QGroupBox):
    def __init__(self, controller) -> None:
        super().__init__("Servidores de destino")
        self.c = controller
        root = QVBoxLayout(self)
        hint = QLabel("Servidores a los que las transmisiones pueden enviar, además de la conexión del panel "
                      "Servidor WMLS. Editar uno actualiza todos los destinos que lo usan.")
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        root.addWidget(hint)
        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        align_headers(self.table)
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setMaximumHeight(160)
        # Sin servidores, la tabla vacía no dice qué hacer: esta línea dice el siguiente paso.
        self.empty_hint = QLabel("Aún no hay servidores de destino. Usa Agregar… para registrar uno; "
                                 "después lo eliges en Transmisión.")
        self.empty_hint.setObjectName("Muted")
        self.empty_hint.setWordWrap(True)
        root.addWidget(self.empty_hint)
        root.addWidget(self.table)
        bar = QHBoxLayout()
        self.status = QLabel()
        self.status.setObjectName("Muted")
        self.status.setWordWrap(True)
        self.add_btn, self.edit_btn = QPushButton("Agregar…"), QPushButton("Editar…")
        self.password_btn, self.test_btn = QPushButton("Contraseña…"), QPushButton("Probar conexión")
        self.remove_btn = QPushButton("Quitar")
        self.remove_btn.setObjectName("Danger")
        bar.addWidget(self.status, 1)
        for b in (self.test_btn, self.password_btn, self.add_btn, self.edit_btn, self.remove_btn):
            bar.addWidget(b)
        root.addLayout(bar)
        self.add_btn.clicked.connect(self._add)
        self.edit_btn.clicked.connect(self._edit)
        self.remove_btn.clicked.connect(self.remove)
        self.password_btn.clicked.connect(self._password)
        self.test_btn.clicked.connect(self.test)
        self.table.itemSelectionChanged.connect(self._update)
        self.table.cellDoubleClicked.connect(lambda *_: self._edit())
        self.c.servers_changed.connect(self.reload)
        self.c.sources_changed.connect(self.reload)
        self.reload()

        apply_icons(self, (
            ("add_btn", "plus", "Agregar servidor · registra un servidor WITSML de destino", False),
            ("edit_btn", "pencil", "Editar · cambia el nombre, la URL o el usuario; actualiza los destinos que lo usan", True),
            ("password_btn", "key-round", "Contraseña · guarda la contraseña del servidor elegido", True),
            ("test_btn", "activity", "Probar conexión · pide GetVersion al servidor elegido", False),
            ("remove_btn", "", "Quitar · borra el servidor del catálogo; pide confirmación si lo usan destinos", False),
        ))
        header_tips(self.table, ("Nombre con el que eliges el servidor en los destinos",
                                 "Dirección del servicio WITSML (WMLS)", "Cuenta con la que se envía",
                                 "Cuántos destinos usan este servidor"))
    def reload(self) -> None:
        keep = self.selected()
        servers = self.c.servers
        self.table.setRowCount(len(servers))
        self.empty_hint.setVisible(not servers)
        for r, s in enumerate(servers):
            users = self.c.server_users(s.name)
            for c, value in enumerate([s.name, s.url, s.user, ", ".join(users) or "—"]):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                self.table.setItem(r, c, item)
        names = [s.name for s in servers]
        if keep in names:
            self.table.selectRow(names.index(keep))
        self._update()

    def selected(self) -> Optional[str]:
        row = self.table.currentRow()
        item = self.table.item(row, 0) if row >= 0 else None
        return item.text() if item else None

    def _update(self) -> None:
        has = self.selected() is not None
        for b in (self.edit_btn, self.remove_btn, self.password_btn, self.test_btn):
            b.setEnabled(has)

    def add_server(self, server: ServerConfig) -> None:
        self.c.put_server(server)

    def _add(self) -> None:
        dlg = ServerDialog(self)
        if dlg.exec() and self._apply(dlg.server(), ""):
            self.status.setText(dlg.apply_password(self.c))

    def _edit(self) -> None:
        server = self.c.server(self.selected() or "")
        if server is None:
            return
        dlg = ServerDialog(self, server)
        if dlg.exec() and self._apply(dlg.server(), server.name):
            self.status.setText(dlg.apply_password(self.c))

    def _apply(self, server: ServerConfig, previous: str) -> bool:
        try:
            self.c.put_server(server, previous_name=previous)
        except ValueError as exc:
            QMessageBox.warning(self, "Servidor", str(exc))
            return False
        return True

    def remove(self) -> None:
        name = self.selected()
        if not name:
            return
        users = self.c.server_users(name)
        if users:
            QMessageBox.warning(self, "Quitar servidor",
                                f"No se puede quitar «{name}»: lo usan {', '.join(users)}. Cambia esos destinos "
                                "a otro servidor primero.")
            return
        if QMessageBox.question(self, "Quitar servidor", f"¿Quitar «{name}» del catálogo?") \
                == QMessageBox.StandardButton.Yes:
            self.c.delete_server(name)

    def _password(self) -> None:
        from features.wits0_ingestion.presentation.sources_panel import PasswordDialog
        server = self.c.server(self.selected() or "")
        if server is None:
            return
        dlg = PasswordDialog(self, server)
        if dlg.exec():
            self.c.set_password(server, dlg.password.text(), dlg.remember.isChecked())
            self.status.setText("Contraseña guardada." if dlg.remember.isChecked() else
                                "Contraseña guardada solo para esta sesión.")

    def test(self) -> None:
        name = self.selected()
        if not name:
            return
        self.status.setText(f"Probando {name}…")

        def done(result) -> None:
            if isinstance(result, str):
                self.status.setText(f"No se pudo conectar a {name}: {result}")
            else:
                self.status.setText(f"Conexión correcta con {name}: {len(result)} pozos visibles para la cuenta.")
        self.c.browse(name, "well", (), done)
