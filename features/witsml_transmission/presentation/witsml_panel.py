"""Panel "Servidor WMLS": conexión, explorador de objetos, detalle y acciones."""
from typing import Dict, List, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QStackedLayout,
    QDialog,
    QMenu,
    QToolButton,
    QInputDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from features.witsml_transmission.domain.models import ObjectType
from features.witsml_transmission.domain.readers import (
    ObjectId,
    log_curve_infos,
    log_curves,
    log_is_time_indexed,
    log_range,
)
from features.witsml_transmission.presentation.forms import time_zone_error
from features.witsml_transmission.presentation.growing_dialogs import (
    AppendLogDialog,
    DeleteLogDataDialog,
    DeleteNodesDialog,
    LogDialog,
    MudLogDialog,
    TrajectoryDialog,
)
from features.witsml_transmission.presentation.summary import pretty_xml, summarize
from features.witsml_transmission.presentation.witsml_controller import ServerInfo, WitsmlController
from shared.licensing import AllowAllGate, LicenseGate, Module, requirement_hint
from shared.timefmt import local_offset

DEFAULT_URL = "https://www.witsml.sentinel.com.mx/witsml"
_ROLE = int(Qt.ItemDataRole.UserRole)
_LOADED = _ROLE + 1
_GROUPS = [(ObjectType.LOG, "Logs"), (ObjectType.TRAJECTORY, "Trayectorias"), (ObjectType.MUDLOG, "MudLogs")]


def _badge(text: str, state: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("Badge")
    label.setProperty("state", state)
    return label


def _set_badge(label: QLabel, text: str, state: str) -> None:
    label.setText(text)
    label.setProperty("state", state)
    label.style().unpolish(label)
    label.style().polish(label)


class MessageBar(QFrame):
    """Mensaje en línea (no modal) para errores WMLS y confirmaciones."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("Message")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 6, 6, 6)
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        close = QPushButton("Cerrar")
        close.clicked.connect(self.hide)
        layout.addWidget(self.text, 1)
        layout.addWidget(close)
        self.hide()

    def show_message(self, text: str, kind: str = "info") -> None:
        self.setProperty("kind", kind)
        self.style().unpolish(self)
        self.style().polish(self)
        self.text.setText(text)
        self.show()


class WellDialog(QDialog):
    def __init__(self, parent: QWidget, *, uid: str = "", name: str = "", time_zone: str = "") -> None:
        super().__init__(parent)
        editing = bool(uid)
        self.has_time_zone = True
        self.setWindowTitle("Editar pozo" if editing else "Nuevo pozo")
        form = QFormLayout(self)
        self.uid = QLineEdit(uid)
        self.uid.setReadOnly(editing)
        self.uid.setPlaceholderText("Identificador único, sin espacios (máx. 64)")
        self.name = QLineEdit(name)
        self.time_zone = QLineEdit(time_zone or local_offset())
        self.time_zone.setToolTip("Desplazamiento respecto de UTC, por ejemplo -06:00")
        form.addRow("UID", self.uid)
        form.addRow("Nombre", self.name)
        form.addRow("Zona horaria", self.time_zone)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Guardar")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)
        self.error = QLabel()
        self.error.setObjectName("Muted")
        form.addRow(self.error)

    def _accept(self) -> None:
        uid, name = self.uid.text().strip(), self.name.text().strip()
        if not uid or " " in uid or len(uid) > 64:
            self.error.setText("El UID es obligatorio, sin espacios y de hasta 64 caracteres.")
            return
        if not name:
            self.error.setText("El nombre es obligatorio.")
            return
        if self.has_time_zone:
            problem = time_zone_error(self.time_zone.text().strip())
            if problem:
                self.error.setText(problem)
                return
        self.accept()


class WellboreDialog(WellDialog):
    def __init__(self, parent: QWidget, *, well_uid: str, uid: str = "", name: str = "") -> None:
        super().__init__(parent, uid=uid, name=name)
        self.setWindowTitle("Editar wellbore" if uid else f"Nuevo wellbore en {well_uid}")
        layout: QFormLayout = self.layout()  # type: ignore[assignment]
        layout.removeRow(self.time_zone)
        self.has_time_zone = False  # el wellbore no tiene zona horaria


class WitsmlPanel(QWidget):
    def __init__(self, controller: WitsmlController, defaults=None, gate: Optional[LicenseGate] = None) -> None:
        """defaults: objeto con config.server_url/server_user y remember_server(url, user)."""
        super().__init__()
        self.gate = gate or AllowAllGate()
        self.c = controller
        self._defaults = defaults
        self._items: Dict[tuple, QTreeWidgetItem] = {}
        self._selected: Optional[ObjectId] = None
        self._context: Optional[ObjectId] = None
        self._detail_xml = ""
        self._names: Dict[str, str] = {}
        self._build()
        self._wire()
        self._update_actions()
        self._update_empty_states()
        if defaults is not None:
            cfg = defaults.config
            if cfg.server_url:
                self.url.setText(cfg.server_url)
            self.user.setText(cfg.server_user)

    # ---- construcción ----------------------------------------------------

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(10)

        header = QHBoxLayout()
        title = QLabel("Servidor WMLS")
        title.setObjectName("Title")
        self.badge = _badge("Sin conexión", "idle")
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(self.badge)
        root.addLayout(header)

        conn = QHBoxLayout()
        self.url = QLineEdit(DEFAULT_URL)
        self.url.setPlaceholderText("https://servidor/witsml")
        self.user = QLineEdit()
        self.user.setPlaceholderText("Cuenta de servicio")
        self.password = QLineEdit()
        self.password.setPlaceholderText("Contraseña")
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        fm = self.password.fontMetrics()
        for w, text in ((self.user, "Cuenta de servicio"), (self.password, "Contraseña")):
            w.setMinimumWidth(fm.horizontalAdvance(text) + 28)  # el texto de ayuda no se corta con letra grande
        self.connect_btn = QPushButton("Conectar")
        self.connect_btn.setObjectName("Primary")
        conn.addWidget(QLabel("URL"))
        conn.addWidget(self.url, 3)
        conn.addWidget(QLabel("Usuario"))
        conn.addWidget(self.user, 1)
        conn.addWidget(QLabel("Contraseña"))
        conn.addWidget(self.password, 1)
        conn.addWidget(self.connect_btn)
        root.addLayout(conn)

        self.server_info = QLabel("Conéctate para ver la versión, las capacidades y los objetos del servidor.")
        self.server_info.setObjectName("Muted")
        self.server_info.setWordWrap(True)
        root.addWidget(self.server_info)

        self.message = MessageBar()
        root.addWidget(self.message)

        actions = QHBoxLayout()
        self.refresh_btn = QPushButton("Actualizar")
        self.refresh_btn.setToolTip("Volver a leer los pozos del servidor (F5)")
        # "Nuevo ▾": una sola entrada para crear; cada opción se habilita según la selección.
        self.new_menu = QMenu(self)
        self.new_well_btn = QAction("Pozo", self)
        self.new_wellbore_btn = QAction("Wellbore", self)
        self.new_log_btn = QAction("Log", self)
        self.new_traj_btn = QAction("Trayectoria", self)
        self.new_mud_btn = QAction("MudLog", self)
        self.new_menu.addAction(self.new_well_btn)
        self.new_menu.addAction(self.new_wellbore_btn)
        self.new_menu.addSeparator()
        for a in (self.new_log_btn, self.new_traj_btn, self.new_mud_btn):
            self.new_menu.addAction(a)
        self.new_btn = QToolButton()
        self.new_btn.setText("Nuevo")
        self.new_btn.setObjectName("Primary")
        self.new_btn.setMenu(self.new_menu)
        self.new_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.new_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.append_btn = QPushButton("Agregar datos")
        self.append_btn.setToolTip("Agrega filas al log, estaciones a la trayectoria o intervalos al mudLog.")
        self.edit_btn = QPushButton("Editar")
        self.delete_data_btn = QPushButton("Borrar datos…")
        self.delete_data_btn.setToolTip("Borra filas o una curva del log, estaciones o intervalos.")
        self.delete_data_btn.setObjectName("Danger")
        self.delete_btn = QPushButton("Borrar")
        self.delete_btn.setObjectName("Danger")
        for b in (self.new_btn, self.refresh_btn):
            actions.addWidget(b)
        actions.addSpacing(12)
        actions.addWidget(self.append_btn)
        actions.addWidget(self.edit_btn)
        actions.addStretch(1)
        actions.addWidget(self.delete_data_btn)
        actions.addWidget(self.delete_btn)
        root.addLayout(actions)

        split = QSplitter(Qt.Orientation.Horizontal)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Objeto"])
        self.tree.setHeaderHidden(True)
        self.tree_empty = QLabel()
        self.tree_empty.setObjectName("EmptyState")
        self.tree_empty.setWordWrap(True)
        self.tree_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        left = QWidget()
        self._tree_stack = QStackedLayout(left)
        self._tree_stack.addWidget(self.tree_empty)
        self._tree_stack.addWidget(self.tree)
        split.addWidget(left)

        self.tabs = QTabWidget()
        self.summary = QTableWidget(0, 2)
        self.summary.setHorizontalHeaderLabels(["Campo", "Valor"])
        self.summary.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.summary.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.summary.verticalHeader().hide()
        self.summary.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.xml = QPlainTextEdit()
        self.xml.setReadOnly(True)
        self.xml.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.tabs.addTab(self.summary, "Resumen")
        self.tabs.addTab(self.xml, "XML")
        self.detail_empty = QLabel()
        self.detail_empty.setObjectName("EmptyState")
        self.detail_empty.setWordWrap(True)
        self.detail_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        right = QWidget()
        self._detail_stack = QStackedLayout(right)
        self._detail_stack.addWidget(self.detail_empty)
        self._detail_stack.addWidget(self.tabs)
        split.addWidget(right)
        split.setSizes([380, 620])
        root.addWidget(split, 1)

    def _wire(self) -> None:
        self.connect_btn.clicked.connect(self._toggle_connection)
        self.password.returnPressed.connect(self._toggle_connection)
        self.refresh_btn.clicked.connect(self._refresh)
        self.new_well_btn.triggered.connect(self._new_well)
        self.new_wellbore_btn.triggered.connect(self._new_wellbore)
        self.delete_data_btn.clicked.connect(self._delete_data)
        self.edit_btn.clicked.connect(self._edit)
        self.new_log_btn.triggered.connect(self._new_log)
        self.new_traj_btn.triggered.connect(self._new_trajectory)
        self.new_mud_btn.triggered.connect(self._new_mudlog)
        self.append_btn.clicked.connect(self._append)
        self.delete_btn.clicked.connect(self._delete)
        self.tree.itemExpanded.connect(self._expand)
        self.tree.currentItemChanged.connect(self._select)

        self.c.busy_changed.connect(self._busy)
        self.c.connected.connect(self._on_connected)
        self.c.disconnected.connect(self._on_disconnected)
        self.c.children_loaded.connect(self._on_children)
        self.c.details_loaded.connect(self._on_details)
        self.c.saved.connect(self._on_saved)
        self.c.deleted.connect(self._on_deleted)
        self.c.append_ready.connect(self._open_append)
        self.c.subnodes_ready.connect(self._open_delete_nodes)
        self.c.error.connect(self._on_error)

    # ---- conexión --------------------------------------------------------

    def _toggle_connection(self) -> None:
        if self.c.is_connected:
            self.c.disconnect()
            return
        url, user = self.url.text().strip(), self.user.text().strip()
        if not url.lower().startswith("https://"):
            self.message.show_message("La URL debe usar HTTPS: el DataStore rechaza WMLS sin TLS.", "error")
            return
        if not user or not self.password.text():
            self.message.show_message("Escribe la cuenta de servicio y su secreto.", "error")
            return
        self.message.hide()
        _set_badge(self.badge, "Conectando…", "busy")
        self._lock_connection(True)
        self.c.connect_to(url, user, self.password.text())

    def _lock_connection(self, locked: bool) -> None:
        """Mientras conecta no se puede editar ni volver a pulsar Conectar (evita conexiones dobles)."""
        for w in (self.url, self.user, self.password, self.connect_btn):
            w.setEnabled(not locked)
        self.connect_btn.setText("Conectando…" if locked else
                                 ("Desconectar" if self.c.is_connected else "Conectar"))

    def _on_connected(self, info: ServerInfo) -> None:
        caps = info.capabilities
        self.password.clear()  # el secreto no se conserva en la interfaz
        if self._defaults is not None:
            self._defaults.remember_server(info.url, self.user.text().strip())
        _set_badge(self.badge, "Conectado", "ok")
        self.connect_btn.setText("Desconectar")
        self.connect_btn.setObjectName("")
        self.connect_btn.style().unpolish(self.connect_btn)
        self.connect_btn.style().polish(self.connect_btn)
        self._lock_connection(False)
        for w in (self.url, self.user, self.password):
            w.setEnabled(False)
        log = caps.limits("WMLS_GetFromStore", "log")
        self.server_info.setText(
            f"{caps.name} {caps.version} · esquema {caps.schema_version} · API {caps.api_version} · "
            f"log: {log.max_data_nodes or '—'} nodos / {log.max_data_points or '—'} puntos por solicitud · "
            f"últimos valores hasta {caps.max_request_latest_values or '—'}")
        self._update_actions()  # con un servidor vacío no hay cambio de selección que lo dispare
        self._refresh()

    def _on_error(self, message: str) -> None:
        if not self.c.is_connected and not self.connect_btn.isEnabled():
            self._lock_connection(False)  # falló la conexión: se puede corregir y reintentar
            _set_badge(self.badge, "Sin conexión", "error")
        self.message.show_message(message, "error")

    def _on_disconnected(self) -> None:
        _set_badge(self.badge, "Sin conexión", "idle")
        self.connect_btn.setText("Conectar")
        self.connect_btn.setObjectName("Primary")
        self.connect_btn.style().unpolish(self.connect_btn)
        self.connect_btn.style().polish(self.connect_btn)
        for w in (self.url, self.user, self.password):
            w.setEnabled(True)
        self.tree.clear()
        self._items.clear()
        self._show_details(None, "")
        self.server_info.setText("Conéctate para ver la versión, las capacidades y los objetos del servidor.")
        self._update_actions()
        self._update_empty_states()

    def _busy(self, busy: bool) -> None:
        self.setCursor(Qt.CursorShape.BusyCursor if busy else Qt.CursorShape.ArrowCursor)
        if not busy and not self.c.is_connected and self.badge.property("state") == "busy":
            _set_badge(self.badge, "Sin conexión", "error")

    # ---- explorador ------------------------------------------------------

    def _refresh(self) -> None:
        if not self.c.is_connected:
            return
        self.tree.clear()
        self._items = {("root",): self.tree.invisibleRootItem()}
        self._show_details(None, "")
        self.c.load_children(("root",))

    def _node(self, parent: QTreeWidgetItem, text: str, uid: str, data: dict, key: Optional[tuple]) -> QTreeWidgetItem:
        item = QTreeWidgetItem([text])
        if uid:
            item.setToolTip(0, f"UID: {uid}")
        item.setData(0, _ROLE, data)
        parent.addChild(item)
        if key is not None:
            item.addChild(QTreeWidgetItem(["Cargando…"]))  # marcador para carga diferida
            item.setData(0, _ROLE + 2, key)
            self._items[key] = item
        return item

    def _update_empty_states(self) -> None:
        connected = self.c.is_connected
        has_wells = self.tree.topLevelItemCount() > 0
        if not connected:
            self.tree_empty.setText("Conéctate al servidor para explorar sus pozos, wellbores, logs, "
                                    "trayectorias y mudLogs.")
        elif not has_wells:
            self.tree_empty.setText("El servidor no tiene pozos visibles para esta cuenta.\n"
                                    "Crea el primero con Nuevo ▸ Pozo.")
        self._tree_stack.setCurrentWidget(self.tree if connected and has_wells else self.tree_empty)
        if self._selected is None:
            self.detail_empty.setText("Selecciona un objeto del árbol para ver su resumen y su XML."
                                      if connected else "Sin datos: conéctate al servidor.")
            self._detail_stack.setCurrentWidget(self.detail_empty)
        else:
            self._detail_stack.setCurrentWidget(self.tabs)

    def _on_children(self, key: tuple, items: List[ObjectId]) -> None:
        parent = self._items.get(key)
        if parent is None:
            return
        parent.takeChildren()
        if key[0] != "root":
            parent.setData(0, _LOADED, True)  # cargado
        if not items and key[0] != "root":
            empty = QTreeWidgetItem(["(vacío)"])
            empty.setDisabled(True)
            parent.addChild(empty)
        for it in items:
            self._names[it.uid] = it.name
            data = {"id": it}
            if it.object_type == "well":
                self._node(parent, it.name or it.uid, it.uid, data, ("well", it.uid))
            elif it.object_type == "wellbore":
                wb = self._node(parent, it.name or it.uid, it.uid, data, None)
                for object_type, label in _GROUPS:
                    self._node(wb, label, "", {"group": object_type, "wellbore": it},
                               ("group", object_type.value, it.uid_well, it.uid))
            else:
                self._node(parent, it.name or it.uid, it.uid, data, None)
        if key[0] == "root":
            self._update_empty_states()

    def reload_node(self, key: tuple) -> None:
        """Otro lugar (p. ej. Transmisión) creó algo bajo este nodo: se vuelve a cargar si ya estaba cargado."""
        item = self._items.get(tuple(key))
        if not self.c.is_connected or item is None:
            return
        if key[0] == "root" or item.data(0, _LOADED):
            self.c.load_children(tuple(key))

    def _expand(self, item: QTreeWidgetItem) -> None:
        key = item.data(0, _ROLE + 2)
        if key and not item.data(0, _LOADED):
            self.c.load_children(tuple(key))

    def _select(self, item: Optional[QTreeWidgetItem], _prev=None) -> None:
        data = item.data(0, _ROLE) if item else None
        self._selected = data.get("id") if isinstance(data, dict) else None
        self._context = self._wellbore_context(data)
        self._detail_xml = ""
        self._update_actions()
        self._update_empty_states()
        if self._selected:
            self.c.load_details(self._selected)
        else:
            self._show_details(None, "")

    def _wellbore_context(self, data) -> Optional[ObjectId]:
        """Wellbore donde se crearían log, trayectoria o mudLog según la selección."""
        if not isinstance(data, dict):
            return None
        if "wellbore" in data:
            return data["wellbore"]
        item = data.get("id")
        if item and item.object_type == "wellbore":
            return item
        if item and item.object_type in ("log", "trajectory", "mudLog"):
            return ObjectId("wellbore", item.uid_wellbore, self._names.get(item.uid_wellbore, ""), item.uid_well)
        return None

    def _on_details(self, item: ObjectId, xml: str) -> None:
        if self._selected == item:
            self._detail_xml = xml
            self._show_details(item, xml)

    def _show_details(self, item: Optional[ObjectId], xml: str) -> None:
        rows = summarize(xml) if xml else []
        self.summary.setRowCount(len(rows))
        for r, (label, value) in enumerate(rows):
            self.summary.setItem(r, 0, QTableWidgetItem(label))
            self.summary.setItem(r, 1, QTableWidgetItem(value))
        self.xml.setPlainText(pretty_xml(xml))

    # ---- acciones --------------------------------------------------------

    def _update_actions(self) -> None:
        on = self.c.is_connected
        sel = self._selected
        kind = sel.object_type if sel else ""
        self.refresh_btn.setEnabled(on)
        self.new_btn.setEnabled(on)
        self.new_well_btn.setEnabled(on)
        self.new_wellbore_btn.setEnabled(on and kind == "well")
        growing = kind in ("log", "trajectory", "mudLog")
        has_wb = on and self._context is not None
        self.new_log_btn.setEnabled(has_wb)
        traj_ok = self.gate.allows(Module.TRAJECTORY)
        self.new_traj_btn.setEnabled(has_wb and traj_ok)
        self.new_traj_btn.setToolTip("" if traj_ok else requirement_hint(Module.TRAJECTORY))
        self.new_mud_btn.setEnabled(has_wb)
        self.append_btn.setEnabled(on and growing)
        self.delete_data_btn.setEnabled(on and growing)
        self.edit_btn.setEnabled(on and bool(kind))
        self.delete_btn.setEnabled(on and bool(sel))

    def _new_well(self) -> None:
        dlg = WellDialog(self)
        if dlg.exec():
            self.c.save_well(dlg.uid.text().strip(), dlg.name.text().strip(), dlg.time_zone.text().strip())

    def _new_wellbore(self) -> None:
        well = self._selected
        if not well:
            return
        dlg = WellboreDialog(self, well_uid=well.uid)
        if dlg.exec():
            self.c.save_wellbore(well.uid, dlg.uid.text().strip(), dlg.name.text().strip(), well.name)

    def _edit(self) -> None:
        sel = self._selected
        if not sel:
            return
        values = dict(summarize(self.xml.toPlainText()))
        if sel.object_type == "well":
            dlg = WellDialog(self, uid=sel.uid, name=sel.name, time_zone=values.get("Zona horaria", ""))
            if dlg.exec():
                self.c.save_well(sel.uid, dlg.name.text().strip(), dlg.time_zone.text().strip())
        elif sel.object_type == "wellbore":
            dlg = WellboreDialog(self, well_uid=sel.uid_well, uid=sel.uid, name=sel.name)
            if dlg.exec():
                self.c.save_wellbore(sel.uid_well, sel.uid, dlg.name.text().strip(),
                                     self._names.get(sel.uid_well, ""))
        else:
            name, ok = QInputDialog.getText(self, "Renombrar", f"Nuevo nombre para {sel.uid}:", text=sel.name)
            if ok and name.strip():
                self.c.rename(sel, name.strip())

    # ---- objetos crecientes ----------------------------------------------

    def _parent_names(self, wb: ObjectId) -> tuple:
        return self._names.get(wb.uid_well, ""), wb.name

    def _new_log(self) -> None:
        wb = self._context
        if not wb:
            return
        dlg = LogDialog(self, self.c.limits("WMLS_AddToStore", ObjectType.LOG))
        if dlg.exec():
            self.c.create_growing(ObjectType.LOG, wb.uid_well, wb.uid, dlg.form(), *self._parent_names(wb))

    def _new_trajectory(self) -> None:
        wb = self._context
        if not wb:
            return
        dlg = TrajectoryDialog(self, self.c.limits("WMLS_AddToStore", ObjectType.TRAJECTORY),
                               dls_per_30m=self._dls_threshold())
        if dlg.exec():
            self.c.create_growing(ObjectType.TRAJECTORY, wb.uid_well, wb.uid, dlg.form(), *self._parent_names(wb))

    def _new_mudlog(self) -> None:
        wb = self._context
        if not wb:
            return
        dlg = MudLogDialog(self, self.c.limits("WMLS_AddToStore", ObjectType.MUDLOG))
        if dlg.exec():
            self.c.create_growing(ObjectType.MUDLOG, wb.uid_well, wb.uid, dlg.form(), *self._parent_names(wb))

    def _append(self) -> None:
        sel = self._selected
        if not sel:
            return
        object_type = ObjectType(sel.object_type)
        limits = self.c.limits("WMLS_UpdateInStore", object_type)
        if object_type == ObjectType.LOG:
            curves = log_curves(self._detail_xml)
            if not curves:
                self.message.show_message("Espera a que cargue el encabezado del log y vuelve a intentar.", "info")
                return
            dlg = AppendLogDialog(self, limits, sel.uid, curves, time_index=log_is_time_indexed(self._detail_xml),
                                  name=sel.name)
            if dlg.exec():
                self.c.append_log(sel, [m for m, _ in curves], [u for _, u in curves], dlg.rows())
        else:
            # Primero se leen los UIDs existentes para no reemplazar estaciones o intervalos.
            self.c.request_append(sel)

    def _dls_threshold(self) -> float:
        settings = getattr(getattr(self._defaults, "config", None), "settings", None)
        return getattr(settings, "dls_warn_per_30m", 10.0)

    def _open_append(self, sel: ObjectId, existing: frozenset) -> None:
        if sel != self._selected:
            return
        object_type = ObjectType(sel.object_type)
        limits = self.c.limits("WMLS_UpdateInStore", object_type)
        if object_type == ObjectType.TRAJECTORY:
            tie_in, unit = self.c.append_context(sel)
            dlg = TrajectoryDialog(self, limits, append_to=sel.uid, name=sel.name, existing_uids=existing,
                                   tie_in=tie_in, length_uom=unit if unit in ("m", "ft") else "",
                                   dls_per_30m=self._dls_threshold(), vs_azimuth=self.c.append_vs_azimuth(sel))
            if dlg.exec():
                self.c.append_stations(sel, dlg.form().stations())
        elif object_type == ObjectType.MUDLOG:
            dlg = MudLogDialog(self, limits, append_to=sel.uid, name=sel.name, existing_uids=existing)
            if dlg.exec():
                self.c.append_intervals(sel, dlg.form().intervals())

    def _delete(self) -> None:
        sel = self._selected
        if not sel:
            return
        answer = QMessageBox.warning(
            self, "Borrar objeto",
            f"Se borrará el {sel.object_type} «{sel.name or sel.uid}» (UID {sel.uid}).\n\n"
            "No hay borrado en cascada: si tiene dependientes, primero hay que borrarlos "
            "(log, mudLog y trayectoria → wellbore → pozo).\n\nEsta acción no se puede deshacer.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel)
        if answer == QMessageBox.StandardButton.Yes:
            self.c.delete(sel)

    def _delete_data(self) -> None:
        sel = self._selected
        if not sel:
            return
        if sel.object_type != "log":
            self.c.request_subnodes(sel)
            return
        curves = log_curve_infos(self._detail_xml)
        if not curves:
            self.message.show_message("Espera a que cargue el encabezado del log y vuelve a intentar.", "info")
            return
        rng = log_range(self._detail_xml)
        time_index = log_is_time_indexed(self._detail_xml)
        dlg = DeleteLogDataDialog(self, sel.name or sel.uid, curves, start=rng.start, end=rng.end,
                                  uom=rng.uom, time_index=time_index)
        if dlg.exec():
            choice = dlg.selection()
            if choice[0] == "curve":
                self.c.delete_log_curve(sel, choice[1])
            else:
                self.c.delete_log_range(sel, choice[1], choice[2], rng.uom, time_index)

    def _open_delete_nodes(self, sel: ObjectId, nodes: list) -> None:
        if sel != self._selected:
            return
        if not nodes:
            self.message.show_message(f"{sel.name or sel.uid} no tiene datos para borrar.", "info")
            return
        title = ("Estaciones de " if sel.object_type == "trajectory" else "Intervalos de ") + (sel.name or sel.uid)
        dlg = DeleteNodesDialog(self, title, nodes)
        if dlg.exec():
            self.c.delete_subnodes(sel, dlg.checked())

    def _on_saved(self, text: str) -> None:
        self.message.show_message(text, "info")
        self._refresh()

    def _on_deleted(self, item: ObjectId) -> None:
        self.message.show_message(f"{item.object_type} {item.uid} borrado.", "info")
        self._refresh()
