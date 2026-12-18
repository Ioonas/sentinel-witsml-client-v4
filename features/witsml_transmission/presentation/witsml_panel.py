"""Panel "Servidor WMLS": conexión, explorador de objetos, detalle y acciones."""
from typing import Dict, List, Optional

from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QStackedLayout,
    QStyle,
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

from features.object_viewer.presentation.viewer import ObjectViewer
from ui.icons import icon, icon_button
from features.witsml_transmission.domain.explorer import History, breadcrumb, short_time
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
from ui.tables import in_bulk

DEFAULT_URL = "https://www.witsml.sentinel.com.mx/witsml"
_ROLE = int(Qt.ItemDataRole.UserRole)
_LOADED = _ROLE + 1
_CONTENT_COLUMNS = ["Nombre", "Tipo", "Rango"]
_COLUMN_TIPS = ["Nombre del objeto; el tooltip trae el UID y el último cambio",
                "Tipo de objeto WITSML (y si el log es de profundidad o de tiempo)",
                "Rango de índices del objeto; ● indica que sigue creciendo (objectGrowing)"]
_KIND_ICON = {"well": "folder", "wellbore": "folder", "group": "folder", "log": "file-text",
              "trajectory": "spline", "mudLog": "layers"}


def _tree_visible() -> bool:
    return QSettings("Sentinel", "WITSML Client").value("explorer/tree_visible", False, type=bool)


def _remember_tree(visible: bool) -> None:
    QSettings("Sentinel", "WITSML Client").setValue("explorer/tree_visible", visible)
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
        self._render_crumbs()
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

        self.conn_row = QWidget()
        conn = QHBoxLayout(self.conn_row)
        conn.setContentsMargins(0, 0, 0, 0)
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
        self.connect_btn.setToolTip("Conectar · valida la cuenta con GetVersion y lee las capacidades (GetCap)")
        self.connect_btn.setObjectName("Primary")
        conn.addWidget(QLabel("URL"))
        conn.addWidget(self.url, 3)
        conn.addWidget(QLabel("Usuario"))
        conn.addWidget(self.user, 1)
        conn.addWidget(QLabel("Contraseña"))
        conn.addWidget(self.password, 1)
        conn.addWidget(self.connect_btn)
        root.addWidget(self.conn_row)

        # Conectado: la conexión se pliega a una línea; los detalles del servidor van en el tooltip.
        self.conn_summary = QWidget()
        folded = QHBoxLayout(self.conn_summary)
        folded.setContentsMargins(0, 0, 0, 0)
        self.conn_summary_label = QLabel()
        self.conn_summary_label.setObjectName("Muted")
        self.change_conn_btn = QToolButton()
        icon_button(self.change_conn_btn, "plug", "Conexión · muestra la URL, el usuario y el botón Desconectar")
        self.change_conn_btn.setCheckable(True)
        folded.addWidget(self.conn_summary_label)
        folded.addWidget(self.change_conn_btn)
        folded.addStretch(1)
        root.addWidget(self.conn_summary)
        self.conn_summary.hide()

        self.server_info = QLabel("Conéctate para ver la versión, las capacidades y los objetos del servidor.")
        self.server_info.setObjectName("Muted")
        self.server_info.setWordWrap(True)
        root.addWidget(self.server_info)

        self.message = MessageBar()
        root.addWidget(self.message)

        # Una sola barra: navegación a la izquierda, acciones con ícono y, al final, lo destructivo con texto.
        bar = QHBoxLayout()
        bar.setSpacing(4)
        self.back_btn, self.fwd_btn, self.up_btn = QToolButton(), QToolButton(), QToolButton()
        icon_button(self.back_btn, "arrow-left", "Atrás · vuelve a la carpeta anterior (Alt+←)")
        icon_button(self.fwd_btn, "arrow-right", "Adelante · rehace la navegación (Alt+→)")
        icon_button(self.up_btn, "arrow-up", "Arriba · sube a la carpeta que contiene esta (Retroceso)")
        for b in (self.back_btn, self.fwd_btn, self.up_btn):
            bar.addWidget(b)
        self.crumbs_box = QHBoxLayout()
        self.crumbs_box.setSpacing(2)
        bar.addSpacing(6)
        bar.addLayout(self.crumbs_box)
        bar.addStretch(1)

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
        self.new_btn.setIcon(icon("plus", "on_accent"))
        self.new_btn.setToolTip("Nuevo · crea un pozo, o dentro de un wellbore un log, trayectoria o mudLog")
        self.new_btn.setObjectName("Primary")
        self.new_btn.setMenu(self.new_menu)
        self.new_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.new_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        bar.addWidget(self.new_btn)

        self.refresh_btn, self.view_btn, self.append_btn = QToolButton(), QToolButton(), QToolButton()
        self.edit_btn, self.download_btn = QToolButton(), QToolButton()
        self.tree_btn, self.detail_toggle = QToolButton(), QToolButton()
        icon_button(self.refresh_btn, "refresh-cw", "Actualizar · vuelve a leer esta carpeta y el árbol (F5)")
        icon_button(self.view_btn, "eye", "Ver · dibuja el log, la trayectoria o el mudLog elegido")
        icon_button(self.append_btn, "list-plus",
                    "Agregar datos · añade filas al log, estaciones a la trayectoria o intervalos al mudLog")
        icon_button(self.edit_btn, "pencil", "Editar · cambia el nombre u otros datos del objeto elegido")
        icon_button(self.download_btn, "download", "Descargar datos · guarda los datos del objeto en un CSV")
        icon_button(self.tree_btn, "panel-left", "Árbol · muestra u oculta el árbol de pozos")
        icon_button(self.detail_toggle, "panel-right", "Detalle · muestra u oculta la vista, el resumen y el XML")
        for b in (self.tree_btn, self.detail_toggle):
            b.setCheckable(True)
        self.detail_toggle.setChecked(True)
        for b in (self.refresh_btn, self.view_btn, self.append_btn, self.edit_btn, self.download_btn):
            bar.addWidget(b)
        bar.addSpacing(6)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Filtrar")
        self.filter.setToolTip("Filtrar · muestra solo lo que contiene este texto en el nombre o el UID")
        self.filter.setClearButtonEnabled(True)
        self.filter.addAction(icon("search"), QLineEdit.ActionPosition.LeadingPosition)
        self.filter.setMaximumWidth(170)
        bar.addWidget(self.filter)
        bar.addWidget(self.tree_btn)
        bar.addWidget(self.detail_toggle)
        bar.addSpacing(6)
        self.delete_data_btn = QPushButton("Borrar datos…")
        self.delete_data_btn.setToolTip("Borrar datos · borra filas o una curva del log, estaciones o intervalos")
        self.delete_data_btn.setObjectName("Danger")
        self.delete_btn = QPushButton("Borrar")
        self.delete_btn.setToolTip("Borrar · elimina el objeto del servidor; pide confirmación")
        self.delete_btn.setObjectName("Danger")
        bar.addWidget(self.delete_data_btn)
        bar.addWidget(self.delete_btn)
        root.addLayout(bar)

        split = QSplitter(Qt.Orientation.Horizontal)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Objeto"])
        self.tree.setHeaderHidden(True)
        self.tree_empty = QLabel()
        self.tree_empty.setObjectName("EmptyState")
        self.tree_empty.setWordWrap(True)
        self.tree_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        left = QWidget()
        self.tree_pane = left
        self._tree_stack = QStackedLayout(left)
        self._tree_stack.addWidget(self.tree_empty)
        self._tree_stack.addWidget(self.tree)
        split.addWidget(left)

        # Contenido de la carpeta actual (centro).
        middle = QWidget()
        self.contents_pane = middle
        self._contents_stack = QStackedLayout(middle)
        self.contents_empty = QLabel()
        self.contents_empty.setObjectName("EmptyState")
        self.contents_empty.setWordWrap(True)
        self.contents_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.contents = QTableWidget(0, len(_CONTENT_COLUMNS))
        self.contents.setHorizontalHeaderLabels(_CONTENT_COLUMNS)
        self.contents.verticalHeader().hide()
        self.contents.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.contents.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.contents.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.contents.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        ch = self.contents.horizontalHeader()
        ch.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        ch.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)  # el nombre manda; se ajusta al cargar
        ch.setStretchLastSection(True)
        self.contents.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self._contents_stack.addWidget(self.contents_empty)
        self._contents_stack.addWidget(self.contents)
        split.addWidget(middle)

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
        self.viewer = ObjectViewer()
        self._view_item: Optional[ObjectId] = None
        self._view_curves: list = []
        self.tabs.addTab(self.viewer, icon("eye"), "Vista")
        self.tabs.addTab(self.summary, "Resumen")
        self.tabs.addTab(self.xml, "XML")
        self.tabs.setTabToolTip(0, "Vista · el objeto dibujado (log, trayectoria o mudLog)")
        self.tabs.setTabToolTip(1, "Resumen · los campos principales del objeto")
        self.tabs.setTabToolTip(2, "XML · la respuesta completa del servidor")
        self.tabs.setCurrentWidget(self.viewer)  # lo primero que se quiere de un log es verlo
        # Espera corta tras elegir: al bajar con las flechas no se lee cada objeto que se cruza.
        self._view_timer = QTimer(self)
        self._view_timer.setSingleShot(True)
        self._view_timer.setInterval(250)
        self._follow_timer = QTimer(self)
        self._follow_timer.setInterval(10_000)
        self.detail_empty = QLabel()
        self.detail_empty.setObjectName("EmptyState")
        self.detail_empty.setWordWrap(True)
        self.detail_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        right = QWidget()
        self._detail_stack = QStackedLayout(right)
        self._detail_stack.addWidget(self.detail_empty)
        self._detail_stack.addWidget(self.tabs)
        split.addWidget(right)
        self._detail_pane = right
        split.setSizes([230, 440, 680])  # la gráfica necesita más ancho que la lista
        left.setVisible(_tree_visible())
        root.addWidget(split, 1)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)

    def _wire(self) -> None:
        self.connect_btn.clicked.connect(self._toggle_connection)
        self.password.returnPressed.connect(self._toggle_connection)
        self.refresh_btn.clicked.connect(self._refresh_all)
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
        self.tree.currentItemChanged.connect(self._tree_navigate)
        self.contents.cellDoubleClicked.connect(lambda r, _c: self.open_row(r))
        self.contents.itemSelectionChanged.connect(self._contents_selected)
        self.contents.customContextMenuRequested.connect(lambda pos: self.context_menu().exec(
            self.contents.viewport().mapToGlobal(pos)))
        self.tree.customContextMenuRequested.connect(lambda pos: self.context_menu().exec(
            self.tree.viewport().mapToGlobal(pos)))
        self.back_btn.clicked.connect(self.go_back)
        self.fwd_btn.clicked.connect(self.go_forward)
        self.up_btn.clicked.connect(self.go_up)
        self.filter.textChanged.connect(self._apply_filter)
        self.detail_toggle.toggled.connect(self._detail_pane.setVisible)
        self.tree_btn.setChecked(self.tree_pane.isVisibleTo(self) or _tree_visible())
        self.tree_btn.toggled.connect(self._toggle_tree)
        self.change_conn_btn.toggled.connect(lambda on: (self.conn_row.setVisible(on), self.server_info.setVisible(on)))
        self.view_btn.clicked.connect(self.open_view)
        self.download_btn.clicked.connect(self._download)
        self.viewer.curves_changed.connect(self._curves_changed)
        self.viewer.follow.toggled.connect(self._follow_toggled)
        self._follow_timer.timeout.connect(lambda: self._load_view(keep_range=True))
        self.c.view_loaded.connect(self._on_view)
        self.c.view_progress.connect(lambda item, rows: self.viewer.show_progress(rows)
                                     if item == self._view_item else None)
        self.viewer.retry.connect(lambda: self._load_view())
        self.viewer.focus_toggled.connect(self._focus_view)
        esc = QShortcut(QKeySequence("Escape"), self)
        esc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        esc.activated.connect(lambda: self.viewer.focus_btn.setChecked(False))
        self._view_timer.timeout.connect(self._auto_view)
        self.tabs.currentChanged.connect(lambda _i: self._view_timer.start()
                                         if self.tabs.currentWidget() is self.viewer else None)
        sc = QShortcut(QKeySequence("F5"), self)
        sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        sc.activated.connect(self._refresh_all)
        for keys, slot in (("Alt+Left", self.go_back), ("Alt+Right", self.go_forward), ("Backspace", self.go_up)):
            sc = QShortcut(QKeySequence(keys), self)
            sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            sc.activated.connect(slot)
        self.c.folder_loaded.connect(self._on_folder)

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
        host = info.url.split("//")[-1].split("/")[0]
        self.conn_summary_label.setText(f"{self.user.text().strip()} @ {host} · {caps.name} {caps.version}")
        self.conn_summary.setToolTip(f"{info.url}\n{self.server_info.text()}")
        self._fold_connection(True)
        self._update_actions()  # con un servidor vacío no hay cambio de selección que lo dispare
        self._refresh()
        self.history = History(("root",))
        self.navigate(("root",), push=False)

    def _fold_connection(self, folded: bool) -> None:
        """Conectado: una línea con cuenta y servidor; el botón de enchufe despliega la fila completa."""
        self.change_conn_btn.blockSignals(True)
        self.change_conn_btn.setChecked(False)
        self.change_conn_btn.blockSignals(False)
        self.conn_row.setVisible(not folded)
        self.server_info.setVisible(not folded)
        self.conn_summary.setVisible(folded)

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
        self.contents.setRowCount(0)
        self._rows = []
        self.history = History(("root",))
        self._render_crumbs()
        self._show_details(None, "")
        self.server_info.setText("Conéctate para ver la versión, las capacidades y los objetos del servidor.")
        self._fold_connection(False)
        self._follow_timer.stop()
        self._view_item = None
        self.viewer.show_message("Elige un log, trayectoria o mudLog para verlo.")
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
        if not connected:
            self.contents_empty.setText("Conéctate al servidor para explorar sus carpetas: pozos, wellbores, "
                                        "logs, trayectorias y mudLogs.")
            self._contents_stack.setCurrentWidget(self.contents_empty)
        if self._selected is None:
            self.detail_empty.setText("Selecciona un objeto en el árbol o en la carpeta para ver su resumen y su XML."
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

    @in_bulk("summary")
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
        self.view_btn.setEnabled(on and growing)
        self.download_btn.setEnabled(on and growing)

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
        if text.startswith("Descargado"):
            return  # una descarga no cambia el servidor
        self._refresh()
        self._reload_folder()

    def _on_deleted(self, item: ObjectId) -> None:
        self.message.show_message(f"{item.object_type} {item.uid} borrado.", "info")
        self._refresh()
        self._reload_folder()

    # ---- explorador de carpetas ----------------------------------------------------

    def navigate(self, key: tuple, push: bool = True) -> None:
        """Abre la carpeta: la consulta en el servidor y actualiza ruta, historial y botones."""
        if not self.c.is_connected:
            return
        if push:
            self.history.go(tuple(key))
        self._folder = tuple(key)
        self._rows = []
        self.contents.blockSignals(True)
        self.contents.setRowCount(0)
        self.contents.blockSignals(False)
        self.contents_empty.setText("Cargando…")
        self._contents_stack.setCurrentWidget(self.contents_empty)
        self._render_crumbs()
        self.c.load_folder(self._folder)

    def _reload_folder(self) -> None:
        if self.c.is_connected and getattr(self, "_folder", None):
            self.navigate(self._folder, push=False)

    def go_back(self) -> None:
        if self.history.can_back:
            self.navigate(self.history.back(), push=False)

    def go_forward(self) -> None:
        if self.history.can_forward:
            self.navigate(self.history.forward(), push=False)

    def go_up(self) -> None:
        parent = History.parent(getattr(self, "_folder", ("root",)))
        if parent is not None:
            self.navigate(parent)

    def go_crumb(self, index: int) -> None:
        crumbs = breadcrumb(self._folder, self._names)
        if 0 <= index < len(crumbs):
            self.navigate(crumbs[index][1])

    def crumb_labels(self) -> List[str]:
        return [label for label, _ in breadcrumb(getattr(self, "_folder", ("root",)), self._names)]

    def _render_crumbs(self) -> None:
        while self.crumbs_box.count():
            w = self.crumbs_box.takeAt(0).widget()
            if w is not None:
                w.hide()  # sin esto queda pintado hasta que Qt procese el borrado diferido
                w.deleteLater()
        connected = self.c.is_connected
        folder = getattr(self, "_folder", ("root",))
        crumbs = breadcrumb(folder, self._names) if connected else []
        for i, (label, _key) in enumerate(crumbs):
            if i:
                sep = QLabel("›")
                sep.setObjectName("Muted")
                self.crumbs_box.addWidget(sep)
            b = QToolButton()
            b.setProperty("crumb", True)
            b.setText(b.fontMetrics().elidedText(label, Qt.TextElideMode.ElideMiddle, 170))
            b.setToolTip(f"Ir a {label}" if i < len(crumbs) - 1 else f"Estás en {label}")
            b.setAutoRaise(True)
            b.setEnabled(i < len(crumbs) - 1)  # el último es donde estás
            b.clicked.connect(lambda _=False, n=i: self.go_crumb(n))
            self.crumbs_box.addWidget(b)
        history = getattr(self, "history", None)
        self.back_btn.setEnabled(connected and bool(history and history.can_back))
        self.fwd_btn.setEnabled(connected and bool(history and history.can_forward))
        self.up_btn.setEnabled(connected and History.parent(folder) is not None)
        self.filter.setEnabled(connected)

    @in_bulk("contents")
    def _on_folder(self, key: tuple, rows) -> None:
        if tuple(key) != getattr(self, "_folder", None):
            return  # llegó tarde: ya se navegó a otra carpeta
        self._rows = list(rows)
        for r in rows:
            if r.uid:
                self._names[r.uid] = r.name
            for uid, name in r.parent_names:  # la ruta usa nombres aunque se llegue directo a la carpeta
                if uid and name:
                    self._names.setdefault(uid, name)
        self._render_crumbs()
        t = self.contents
        t.blockSignals(True)
        t.setRowCount(len(rows))
        for i, r in enumerate(rows):
            cells = [r.name, r.type_label, r.range_text + (" ●" if r.growing else "")]
            tip = "\n".join(x for x in (r.name, f"UID {r.uid}" if r.uid else "",
                                         f"Último cambio {short_time(r.last_change)}" if r.last_change else "",
                                         "Sigue creciendo (objectGrowing)" if r.growing else "") if x)
            kind = r.key[0] if r.kind == "folder" else r.key[0]
            for c, v in enumerate(cells):
                item = QTableWidgetItem(v)
                item.setToolTip(tip)
                if c == 0:
                    item.setIcon(icon(_KIND_ICON.get(kind, "file-text")))
                t.setItem(i, c, item)
        t.blockSignals(False)
        t.resizeColumnToContents(0)
        t.setColumnWidth(0, max(140, min(t.columnWidth(0), 220)))  # deja ver Tipo y Rango sin barra horizontal  # nombres largos: recorte al centro + tooltip
        if rows:
            self._contents_stack.setCurrentWidget(self.contents)
        else:
            what = {"root": "pozos", "well": "wellbores"}.get(key[0]) or {
                "log": "logs", "trajectory": "trayectorias", "mudLog": "mudLogs"}.get(key[1] if len(key) > 1 else "", "")
            self.contents_empty.setText(f"Esta carpeta no tiene {what}. Usa «Nuevo» para crear uno.")
            self._contents_stack.setCurrentWidget(self.contents_empty)
        self._apply_filter()

    def _apply_filter(self) -> None:
        needle = self.filter.text().strip().lower()
        for i, r in enumerate(getattr(self, "_rows", [])):
            self.contents.setRowHidden(i, bool(needle) and needle not in f"{r.name} {r.uid}".lower())

    def _row(self, index: int):
        rows = getattr(self, "_rows", [])
        return rows[index] if 0 <= index < len(rows) else None

    def open_row(self, index: int) -> None:
        """Doble clic: entra en la carpeta, o muestra el detalle del objeto."""
        r = self._row(index)
        if r is None:
            return
        if r.kind == "folder":
            self.navigate(r.key)
        else:
            self.contents.selectRow(index)
            self.open_view()

    def _object_id(self, r) -> Optional[ObjectId]:
        if r is None:
            return None
        if r.kind == "object":
            kind, w, b, uid = r.key
            return ObjectId(kind, uid, r.name, w, b)
        if r.key[0] == "well":
            return ObjectId("well", r.uid, r.name)
        if r.key[0] == "wellbore":
            return ObjectId("wellbore", r.uid, r.name, r.key[1])
        return None

    def _contents_selected(self) -> None:
        rows = self.contents.selectionModel().selectedRows()
        if not rows:
            return  # al recargar la tabla no se pierde lo elegido en el árbol
        r = self._row(rows[0].row())
        oid = self._object_id(r)
        if r is not None and oid is None and r.key and r.key[0] == "group":
            data = {"group": r.key[1], "wellbore": ObjectId("wellbore", r.key[3],
                                                                         self._names.get(r.key[3], ""), r.key[2])}
        else:
            data = {"id": oid} if oid else None
            if data is None and self._folder[0] == "group":
                data = {"group": self._folder[1],
                        "wellbore": ObjectId("wellbore", self._folder[3], self._names.get(self._folder[3], ""),
                                             self._folder[2])}
        self._select_data(data)

    def _select_data(self, data) -> None:
        self._selected = data.get("id") if isinstance(data, dict) else None
        self._context = self._wellbore_context(data)
        self._detail_xml = ""
        self._update_actions()
        self._update_empty_states()  # el detalle sale del estado vacío también al elegir en la carpeta
        if self._selected:
            self.c.load_details(self._selected)
            self._view_timer.start()
        else:
            self._show_details(None, "")

    def _tree_navigate(self, item: Optional[QTreeWidgetItem], _prev=None) -> None:
        """Elegir en el árbol abre esa carpeta en el contenido (un objeto abre su carpeta)."""
        data = item.data(0, _ROLE) if item else None
        if not isinstance(data, dict) or not self.c.is_connected:
            return
        if "group" in data:
            wb = data["wellbore"]
            key = ("group", str(getattr(data["group"], "value", data["group"])), wb.uid_well, wb.uid)
        else:
            oid = data.get("id")
            if oid is None:
                return
            key = {"well": ("well", oid.uid), "wellbore": ("wellbore", oid.uid_well, oid.uid)}.get(
                oid.object_type, ("group", oid.object_type, oid.uid_well, oid.uid_wellbore))
        if key != getattr(self, "_folder", None):
            self.navigate(key)

    def _path_of(self, oid: ObjectId) -> str:
        labels = self.crumb_labels()
        return " › ".join(labels + ([oid.name or oid.uid] if oid else []))

    def copy_uid(self) -> None:
        if self._selected:
            QApplication.clipboard().setText(self._selected.uid)

    def copy_path(self) -> None:
        if self._selected:
            QApplication.clipboard().setText(self._path_of(self._selected))

    def download_to(self, path: str) -> None:
        if self._selected and self._selected.object_type in ("log", "trajectory", "mudLog"):
            self.message.show_message("Descargando…", "info")
            self.c.download(self._selected, path)

    def _download(self) -> None:
        sel = self._selected
        if not sel:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Descargar datos", f"{sel.name or sel.uid}.csv", "CSV (*.csv)")
        if path:
            self.download_to(path)

    def _save_xml(self) -> None:
        sel = self._selected
        if not sel or not self._detail_xml:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Guardar XML", f"{sel.name or sel.uid}.xml", "XML (*.xml)")
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write(self._detail_xml)
            self.message.show_message(f"XML guardado en {path}.", "info")

    def context_menu(self) -> QMenu:
        """Clic derecho: las acciones del objeto o la carpeta elegida, habilitadas según su tipo."""
        menu = QMenu(self)
        sel = self._selected
        kind = sel.object_type if sel else ""
        growing = kind in ("log", "trajectory", "mudLog")
        rows = self.contents.selectionModel().selectedRows()
        r = self._row(rows[0].row()) if rows else None
        if r is not None and r.kind == "folder":
            menu.addAction("Abrir", lambda: self.navigate(r.key))
            menu.addSeparator()
        for action in (self.new_well_btn, self.new_wellbore_btn, self.new_log_btn, self.new_traj_btn,
                       self.new_mud_btn):
            if action.isEnabled():
                menu.addAction(f"Nuevo {action.text().lower()}…", action.trigger)
        menu.addSeparator()
        if growing:
            menu.addAction("Agregar datos…", self._append)
        if kind:
            menu.addAction("Editar…", self._edit)
        if growing:
            menu.addAction("Descargar datos…", self._download)
        if sel:
            menu.addAction("Guardar XML…", self._save_xml)
            menu.addAction("Copiar UID", self.copy_uid)
            menu.addAction("Copiar ruta", self.copy_path)
            menu.addSeparator()
        if growing:
            menu.addAction("Borrar datos…", self._delete_data)
        if sel:
            menu.addAction("Borrar…", self._delete)
        return menu

    # ---- visor -----------------------------------------------------------------------------

    def open_view(self) -> None:
        """Dibuja el objeto elegido en la pestaña Vista (log, trayectoria o mudLog)."""
        sel = self._selected
        if not sel or sel.object_type not in ("log", "trajectory", "mudLog"):
            return
        if self._view_item != sel:
            self._view_curves = []
            self.viewer.follow.setChecked(False)
        self._view_item = sel
        row = next((r for r in getattr(self, "_rows", []) if r.kind == "object" and r.uid == sel.uid), None)
        growing = row is None or row.growing  # desde el árbol no se sabe: se permite
        self.viewer.follow.setEnabled(growing)
        if not growing:
            self.viewer.follow.setChecked(False)
        self.viewer.follow.setToolTip(
            "Seguir · vuelve a leer cada 10 s y muestra el último dato" if growing
            else "Seguir · no disponible: este objeto no está creciendo (objectGrowing = false)")
        self.detail_toggle.setChecked(True)
        self.tabs.setCurrentWidget(self.viewer)
        self.viewer.show_loading(sel.name or sel.uid)
        self._load_view()

    def _auto_view(self) -> None:
        """Con la Vista abierta, elegir un log, trayectoria o mudLog lo dibuja sin más clics."""
        sel = self._selected
        if self.tabs.currentWidget() is not self.viewer or not self.detail_toggle.isChecked():
            return  # con el Resumen o el XML abiertos, o el detalle oculto, no se leen datos
        if sel and sel.object_type in ("log", "trajectory", "mudLog"):
            if sel != self._view_item:
                self.open_view()
        elif sel and self._view_item is None:
            self.viewer.show_message(f"{sel.name or sel.uid} es una carpeta: elige un log, trayectoria o mudLog "
                                     "para verlo aquí.")

    def _load_view(self, keep_range: bool = False) -> None:
        if self._view_item is None or not self.c.is_connected:
            return
        self._keep_range = keep_range
        self.c.load_view(self._view_item, self._view_curves)

    def _on_view(self, item: ObjectId, payload) -> None:
        if item != self._view_item:
            return  # llegó tarde: ya se eligió otro objeto
        kind, data = payload
        if kind == "error":
            self.viewer.show_error(data)
        elif kind == "log":
            self.viewer.show_log(data, keep_range=getattr(self, "_keep_range", False))
        elif kind == "trajectory":
            self.viewer.show_trajectory(*data)
        elif kind == "mudLog":
            self.viewer.show_mudlog(data)
        else:
            self.viewer.show_message(data)

    def _curves_changed(self, curves: list) -> None:
        self._view_curves = curves
        self._load_view(keep_range=True)

    def _follow_toggled(self, on: bool) -> None:
        if on:
            self._follow_timer.start()
            self._load_view(keep_range=True)
        else:
            self._follow_timer.stop()

    def _focus_view(self, on: bool) -> None:
        """Ampliar: la gráfica ocupa el espacio de la carpeta y del árbol; Esc o el botón lo deshacen."""
        self.contents_pane.setVisible(not on)
        self.tree_pane.setVisible(not on and self.tree_btn.isChecked())
        if on:
            self.detail_toggle.setChecked(True)

    def _toggle_tree(self, on: bool) -> None:
        self.tree_pane.setVisible(on)
        _remember_tree(on)

    def _refresh_all(self) -> None:
        self._refresh()
        self._reload_folder()

