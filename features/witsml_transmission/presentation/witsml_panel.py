"""Panel "Servidor WMLS": conexión, explorador de objetos, detalle y acciones."""
from typing import Dict, List, Optional

from datetime import datetime

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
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
    QVBoxLayout,
    QWidget,
)

from features.object_viewer.presentation.viewer import ObjectViewer
from ui import layout_memory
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
from ui.password import add_reveal, hide as hide_password
from ui.empty_state import EmptyState
from ui.fit import keep_placeholder_visible, refit_placeholder

DEFAULT_URL = "https://www.witsml.sentinel.com.mx/witsml"
_CONTENT_COLUMNS = ["Nombre", "Tipo", "Rango"]
_COLUMN_TIPS = ["Nombre del objeto; el tooltip trae el UID y el último cambio",
                "Tipo de objeto WITSML (y si el log es de profundidad o de tiempo)",
                "Rango de índices del objeto; ● indica que sigue creciendo (objectGrowing)"]
_KIND_ICON = {"well": "folder", "wellbore": "folder", "group": "folder", "log": "file-text",
              "trajectory": "spline", "mudLog": "layers"}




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


def _missing(error: str) -> bool:
    """El servidor dice que el objeto no existe (-433) o la lectura no lo encontró."""
    low = error.lower()
    return "-433" in low or "no existe" in low or "not exist" in low or "no se encontró el objeto" in low


class WitsmlPanel(QWidget):
    def __init__(self, controller: WitsmlController, defaults=None, gate: Optional[LicenseGate] = None) -> None:
        """defaults: objeto con config.server_url/server_user y remember_server(url, user)."""
        super().__init__()
        self.gate = gate or AllowAllGate()
        self.c = controller
        self._defaults = defaults
        # Última lectura de cada carpeta: la ruta despliega sus niveles sin volver a pedirlos.
        self._cache: Dict[tuple, list] = {}
        self._crumb_menus: Dict[tuple, QMenu] = {}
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
        self.reload_servers()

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
        add_reveal(self.password)
        for w in (self.user, self.password):  # el texto de ayuda no se corta, con letra grande ni con el tema
            keep_placeholder_visible(w)
        self.connect_btn = QPushButton("Conectar")
        self.connect_btn.setToolTip("Conectar · valida la cuenta con GetVersion y lee las capacidades (GetCap)")
        self.connect_btn.setObjectName("Primary")
        # Servidores de destino de Configuración: URL, cuenta y contraseña guardada en un clic.
        self.server_combo = QComboBox()
        self.server_combo.setToolTip("Servidor · uno del catálogo de Configuración (usa su contraseña guardada) "
                                     "u «Otro servidor» para escribir la URL y la cuenta")
        self.server_combo.setAccessibleName("Servidor")
        conn.addWidget(QLabel("Servidor"))
        conn.addWidget(self.server_combo, 2)
        # URL y usuario solo con «Otro servidor»: los del catálogo ya los tienen (y con letra grande no cabrían).
        self.url_label, self.user_label = QLabel("URL"), QLabel("Usuario")
        conn.addWidget(self.url_label)
        conn.addWidget(self.url, 3)
        conn.addWidget(self.user_label)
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

        # Fila 1, como un explorador de archivos: Atrás, Adelante, Arriba, la ruta, el filtro y Actualizar.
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
        root.addLayout(bar)
        # Fila 2: acciones sobre lo elegido; lo destructivo al final con texto.
        actions = QHBoxLayout()
        actions.setSpacing(4)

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
        actions.addWidget(self.new_btn)

        self.refresh_btn, self.view_btn, self.append_btn = QToolButton(), QToolButton(), QToolButton()
        self.edit_btn, self.download_btn = QToolButton(), QToolButton()
        self.detail_toggle = QToolButton()
        icon_button(self.refresh_btn, "refresh-cw",
                    "Actualizar · vuelve a leer esta carpeta sin perder lo elegido (F5)")
        icon_button(self.view_btn, "eye", "Ver · dibuja el log, la trayectoria o el mudLog elegido")
        icon_button(self.append_btn, "list-plus",
                    "Agregar datos · añade filas al log, estaciones a la trayectoria o intervalos al mudLog")
        icon_button(self.edit_btn, "pencil", "Editar · cambia el nombre u otros datos del objeto elegido")
        icon_button(self.download_btn, "download", "Descargar datos · guarda los datos del objeto en un CSV")
        icon_button(self.detail_toggle, "panel-right", "Detalle · muestra u oculta la vista, el resumen y el XML")
        self.detail_toggle.setCheckable(True)
        self.detail_toggle.setChecked(True)
        for b in (self.view_btn, self.append_btn, self.edit_btn, self.download_btn):
            actions.addWidget(b)
        actions.addSpacing(6)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Filtrar")
        self.filter.setToolTip("Filtrar · muestra solo lo que contiene este texto en el nombre o el UID")
        self.filter.setClearButtonEnabled(True)
        self.filter.addAction(icon("search"), QLineEdit.ActionPosition.LeadingPosition)
        self.filter.setMaximumWidth(170)
        bar.addWidget(self.filter)
        bar.addWidget(self.refresh_btn)
        actions.addStretch(1)
        actions.addWidget(self.detail_toggle)
        actions.addSpacing(6)
        self.delete_data_btn = QPushButton("Borrar datos…")
        self.delete_data_btn.setToolTip("Borrar datos · borra filas o una curva del log, estaciones o intervalos")
        self.delete_data_btn.setObjectName("Danger")
        self.delete_btn = QPushButton("Borrar")
        self.delete_btn.setToolTip("Borrar · elimina el objeto del servidor; pide confirmación")
        self.delete_btn.setObjectName("Danger")
        actions.addWidget(self.delete_data_btn)
        actions.addWidget(self.delete_btn)
        root.addLayout(actions)

        split = QSplitter(Qt.Orientation.Horizontal)
        # Contenido de la carpeta actual (izquierda); debajo, cuántos elementos y cuándo se leyó.
        middle = QWidget()
        self.contents_pane = middle
        mv = QVBoxLayout(middle)
        mv.setContentsMargins(0, 0, 0, 0)
        mv.setSpacing(4)
        stack_host = QWidget()
        self._contents_stack = QStackedLayout(stack_host)
        mv.addWidget(stack_host, 1)
        self.folder_status = QLabel()
        self.folder_status.setObjectName("Muted")
        mv.addWidget(self.folder_status)
        self.contents_empty = EmptyState("", "server")
        self.contents_empty.setAction("Conectar", lambda: self.connect_btn.click(),
                                      "Conecta al servidor WMLS para explorar sus carpetas")
        self.contents = QTableWidget(0, len(_CONTENT_COLUMNS))
        self.contents.setHorizontalHeaderLabels(_CONTENT_COLUMNS)
        self.contents.verticalHeader().hide()
        self.contents.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.contents.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.contents.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.contents.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        ch = self.contents.horizontalHeader()
        ch.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        ch.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)  # el nombre llena el ancho que dejan Tipo y Rango
        layout_memory.remember_header("servidor.contenidos", ch)  # ancho y orden de las columnas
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
        self.viewer.empty.setAction("Ver carpetas", lambda: self.contents.setFocus(),
                                    "Lleva el foco a la lista de carpetas y objetos")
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
        self.detail_empty = EmptyState("", "file-text")
        self.contents_empty.pin_top()  # ambos estados empiezan a la misma altura
        self.detail_empty.pin_top()
        right = QWidget()
        self._detail_stack = QStackedLayout(right)
        self._detail_stack.addWidget(self.detail_empty)
        self._detail_stack.addWidget(self.tabs)
        split.addWidget(right)
        self._detail_pane = right
        split.setSizes([500, 760])  # la gráfica necesita más ancho que la lista
        layout_memory.remember_splitter("servidor.principal", split)
        root.addWidget(split, 1)

    def _wire(self) -> None:
        self.connect_btn.clicked.connect(self._toggle_connection)
        self.server_combo.currentIndexChanged.connect(self._server_chosen)
        if self._defaults is not None and hasattr(self._defaults, "servers_changed"):
            self._defaults.servers_changed.connect(self.reload_servers)
        if self._defaults is not None and hasattr(self._defaults, "passwords_changed"):
            # Una contraseña guardada en un destino (Transmisión) o en Configuración sirve aquí sin reabrir.
            self._defaults.passwords_changed.connect(lambda *_: self._server_chosen())
        self.password.returnPressed.connect(self._toggle_connection)
        self.refresh_btn.clicked.connect(self.refresh_folder)
        self.new_well_btn.triggered.connect(self._new_well)
        self.new_wellbore_btn.triggered.connect(self._new_wellbore)
        self.delete_data_btn.clicked.connect(self._delete_data)
        self.edit_btn.clicked.connect(self._edit)
        self.new_log_btn.triggered.connect(self._new_log)
        self.new_traj_btn.triggered.connect(self._new_trajectory)
        self.new_mud_btn.triggered.connect(self._new_mudlog)
        self.append_btn.clicked.connect(self._append)
        self.delete_btn.clicked.connect(self._delete)
        self.contents.cellDoubleClicked.connect(lambda r, _c: self.open_row(r))
        self.contents.itemSelectionChanged.connect(self._contents_selected)
        self.contents.customContextMenuRequested.connect(lambda pos: self.context_menu().exec(
            self.contents.viewport().mapToGlobal(pos)))
        self.back_btn.clicked.connect(self.go_back)
        self.fwd_btn.clicked.connect(self.go_forward)
        self.up_btn.clicked.connect(self.go_up)
        self.filter.textChanged.connect(self._apply_filter)
        self.detail_toggle.toggled.connect(self._detail_pane.setVisible)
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
        sc.activated.connect(self.refresh_folder)
        for keys, slot in (("Alt+Left", self.go_back), ("Alt+Right", self.go_forward), ("Backspace", self.go_up)):
            sc = QShortcut(QKeySequence(keys), self)
            sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            sc.activated.connect(slot)
        self.c.folder_loaded.connect(self._on_folder)

        self.c.busy_changed.connect(self._busy)
        self.c.connected.connect(self._on_connected)
        self.c.disconnected.connect(self._on_disconnected)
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
        secret = self.password.text() or self._saved_password()
        if not user or not secret:
            self.message.show_message("Escribe la cuenta de servicio y su secreto.", "error")
            return
        self.message.hide()
        _set_badge(self.badge, "Conectando…", "busy")
        self._lock_connection(True)
        self.c.connect_to(url, user, secret)

    # ---- servidores del catálogo ------------------------------------------------------

    def _catalog(self) -> list:
        return list(getattr(self._defaults, "servers", []) or [])

    def reload_servers(self) -> None:
        """Lista «Otro servidor» y los servidores de destino de Configuración; conserva el elegido."""
        keep = self.server_combo.currentData()
        self.server_combo.blockSignals(True)
        self.server_combo.clear()
        self.server_combo.addItem("Otro servidor (escribir)", "")
        for k, s in enumerate(self._catalog(), start=1):
            self.server_combo.addItem(f"{s.name} · {s.user}", s.name)
            self.server_combo.setItemData(k, s.label() + f"\n{s.url}", Qt.ItemDataRole.ToolTipRole)
        index = self.server_combo.findData(keep) if keep else -1
        if index < 0:  # al abrir: el último servidor usado, si es del catálogo
            url, user = self.url.text().strip(), self.user.text().strip()
            match = next((s for s in self._catalog() if s.url == url and s.user == user), None)
            index = self.server_combo.findData(match.name) if match else 0
        self.server_combo.setCurrentIndex(max(0, index))
        self.server_combo.blockSignals(False)
        self._server_chosen()

    def _chosen_server(self):
        name = self.server_combo.currentData()
        return next((s for s in self._catalog() if s.name == name), None) if name else None

    def _saved_password(self) -> str:
        server = self._chosen_server()
        finder = getattr(self._defaults, "password_for", None)
        return (finder(server) or "") if server is not None and finder is not None else ""

    def _server_chosen(self, *_args) -> None:
        server = self._chosen_server()
        if server is not None:
            self.url.setText(server.url)
            self.user.setText(server.user)
        catalog = server is not None and not self.c.is_connected
        for w in (self.url, self.user, self.url_label, self.user_label):  # del catálogo: se editan en Configuración
            w.setVisible(server is None)
        self.server_combo.setToolTip(f"{server.label()}\n{server.url}\nSe edita en Configuración › Servidores de destino."
                                     if server is not None else "Servidor · uno del catálogo de Configuración "
                                     "(usa su contraseña guardada) u «Otro servidor» para escribir la URL y la cuenta")
        saved = bool(self._saved_password())
        self.password.setPlaceholderText("Guardada (o escribe otra)" if saved else "Contraseña")
        refit_placeholder(self.password)
        self.password.setToolTip("Se usa la contraseña guardada en Configuración › Servidores de destino."
                                 if saved else "")
        if catalog and saved:
            self.connect_btn.setFocus()

    def _lock_connection(self, locked: bool) -> None:
        """Mientras conecta no se puede editar ni volver a pulsar Conectar (evita conexiones dobles)."""
        for w in (self.url, self.user, self.password, self.connect_btn, self.server_combo):
            w.setEnabled(not locked)
        self.connect_btn.setText("Conectando…" if locked else
                                 ("Desconectar" if self.c.is_connected else "Conectar"))

    def _on_connected(self, info: ServerInfo) -> None:
        caps = info.capabilities
        self.password.clear()  # el secreto no se conserva en la interfaz
        hide_password(self.password)
        if self._defaults is not None:
            self._defaults.remember_server(info.url, self.user.text().strip())
        _set_badge(self.badge, "Conectado", "ok")
        self.connect_btn.setText("Desconectar")
        self.connect_btn.setObjectName("")
        self.connect_btn.style().unpolish(self.connect_btn)
        self.connect_btn.style().polish(self.connect_btn)
        self._lock_connection(False)
        for w in (self.url, self.user, self.password, self.server_combo):
            w.setEnabled(False)
        log = caps.limits("WMLS_GetFromStore", "log")
        self.server_info.setText(
            f"{caps.name} {caps.version} · esquema {caps.schema_version} · API {caps.api_version} · "
            f"log: {log.max_data_nodes or '—'} nodos / {log.max_data_points or '—'} puntos por solicitud · "
            f"últimos valores hasta {caps.max_request_latest_values or '—'}")
        host = info.url.split("//")[-1].split("/")[0]
        server = self._chosen_server()
        self.conn_summary_label.setText((f"{server.name} · " if server is not None else "")
                                        + f"{self.user.text().strip()} @ {host} · {caps.name} {caps.version}")
        self.conn_summary.setToolTip(f"{info.url}\n{self.server_info.text()}")
        self._fold_connection(True)
        self._update_actions()  # con un servidor vacío no hay cambio de selección que lo dispare
        self._cache.clear()
        self._update_empty_states()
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
        if self.c.is_connected:
            # Sesión activa: el fallo no la cierra; el indicador dice que el servidor no respondió.
            _set_badge(self.badge, "Sin respuesta", "warn")
        elif not self.connect_btn.isEnabled():
            self._lock_connection(False)  # falló la conexión: se puede corregir y reintentar
            _set_badge(self.badge, "Sin conexión", "error")
        self.message.show_message(message, "error")

    def _on_disconnected(self) -> None:
        _set_badge(self.badge, "Sin conexión", "idle")
        self.connect_btn.setText("Conectar")
        self.connect_btn.setObjectName("Primary")
        self.connect_btn.style().unpolish(self.connect_btn)
        self.connect_btn.style().polish(self.connect_btn)
        for w in (self.url, self.user, self.password, self.server_combo):
            w.setEnabled(True)
        self._cache.clear()
        self.contents.setRowCount(0)
        self.folder_status.clear()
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
        if not busy and self.c.is_connected and self.badge.property("state") == "warn":
            _set_badge(self.badge, "Conectado", "ok")  # una operación posterior sí respondió

    # ---- explorador ------------------------------------------------------

    def _update_empty_states(self) -> None:
        connected = self.c.is_connected
        if not connected:
            self.contents_empty.setText("No hay conexión al servidor.")
            self._contents_stack.setCurrentWidget(self.contents_empty)
        if self._selected is None:
            if connected:
                self.detail_empty.setText("No hay objeto seleccionado.")
                self.detail_empty.setAction("Ver carpetas", lambda: self.contents.setFocus(),
                                            "Lleva el foco a la lista de carpetas y objetos")
            else:
                self.detail_empty.setText("No hay conexión al servidor.")
                self.detail_empty.setAction("Conectar", lambda: self.connect_btn.click(),
                                            "Conecta al servidor WMLS para explorar sus carpetas")
            self._detail_stack.setCurrentWidget(self.detail_empty)
        else:
            self._detail_stack.setCurrentWidget(self.tabs)

    def reload_node(self, key: tuple) -> None:
        """Otra sección (p. ej. Transmisión) creó algo en esta carpeta: se olvida su lectura y, si es la actual,
        se actualiza en su lugar."""
        key = tuple(key)
        self._cache.pop(key, None)
        if self.c.is_connected and key == getattr(self, "_folder", None):
            self.refresh_folder()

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

    def import_survey(self, path: str) -> str:
        """Importa una encuesta (arrastre o diálogo) como trayectoria del wellbore seleccionado.

        Devuelve el texto de la barra: el motivo si no se puede importar, o un aviso al terminar.
        """
        from pathlib import Path as _Path
        if not self.c.is_connected:
            return "Para importar la encuesta, conéctate al servidor WMLS."
        wb = self._context
        if not wb:
            return "Para importar la encuesta, selecciona un wellbore en el Explorador."
        dlg = TrajectoryDialog(self, self.c.limits("WMLS_AddToStore", ObjectType.TRAJECTORY),
                               dls_per_30m=self._dls_threshold())
        dlg.import_file(path)
        if dlg.exec():
            self.c.create_growing(ObjectType.TRAJECTORY, wb.uid_well, wb.uid, dlg.form(), *self._parent_names(wb))
            return f"Encuesta «{_Path(path).name}» enviada como trayectoria."
        return ""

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
            f"Se borrará el {sel.object_type} «{sel.name or sel.uid}» (UID {sel.uid}) "
            f"en el servidor {self.c.url}.\n\n"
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
                                  uom=rng.uom, time_index=time_index, server=self.c.url)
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
        dlg = DeleteNodesDialog(self, title, nodes, server=self.c.url)
        if dlg.exec():
            self.c.delete_subnodes(sel, dlg.checked())

    def _on_saved(self, text: str) -> None:
        self.message.show_message(text, "info")
        if text.startswith("Descargado"):
            return  # una descarga no cambia el servidor
        self.refresh_folder()

    def _on_deleted(self, item: ObjectId) -> None:
        view = self._view_item
        if view is not None and (
                item == view
                or (item.object_type == "well" and item.uid == view.uid_well)
                or (item.object_type == "wellbore" and item.uid == view.uid_wellbore and item.uid_well == view.uid_well)):
            self._clear_view(f"«{view.name or view.uid}» se borró del servidor.")
        self.message.show_message(f"{item.object_type} {item.uid} borrado.", "info")
        self.refresh_folder()

    # ---- explorador de carpetas ----------------------------------------------------

    def navigate(self, key: tuple, push: bool = True) -> None:
        """Abre la carpeta: la consulta en el servidor y actualiza ruta, historial y botones."""
        if not self.c.is_connected:
            return
        if push:
            self.history.go(tuple(key))
        if self._view_item is not None and self._view_folder() != tuple(key):
            self._clear_view("Elige un log, trayectoria o mudLog para verlo.")  # la Vista sigue a la carpeta
        self._folder = tuple(key)
        self._rows = []
        self.contents.blockSignals(True)
        self.contents.setRowCount(0)
        self.contents.blockSignals(False)
        self.contents_empty.setText("Cargando…")
        self._contents_stack.setCurrentWidget(self.contents_empty)
        self.folder_status.setText("Cargando…")
        self._render_crumbs()
        self.c.load_folder(self._folder)

    def refresh_folder(self) -> None:
        """Vuelve a leer la carpeta actual sin vaciarla: se conservan la fila elegida, el desplazamiento y la
        Vista. Si la carpeta aún no tiene filas (se está cargando), es lo mismo que navegar."""
        if not self.c.is_connected or not getattr(self, "_folder", None):
            return
        if not getattr(self, "_rows", None):
            self.navigate(self._folder, push=False)
            return
        self.folder_status.setText("Actualizando…")
        self.c.load_folder(self._folder)

    def _reload_folder(self) -> None:
        self.refresh_folder()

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
                self.crumbs_box.addWidget(self._crumb_arrow(i - 1, crumbs))
            b = QToolButton()
            b.setProperty("crumb", True)
            b.setText(b.fontMetrics().elidedText(label, Qt.TextElideMode.ElideMiddle, 240))
            b.setToolTip(f"Ir a {label}" if i < len(crumbs) - 1 else f"Estás en {label}")
            b.setAutoRaise(True)
            b.setEnabled(i < len(crumbs) - 1)  # el último es donde estás
            b.clicked.connect(lambda _=False, n=i: self.go_crumb(n))
            self.crumbs_box.addWidget(b)
        if crumbs and crumbs[-1][1][0] != "group":  # dentro de un grupo solo hay objetos, no carpetas
            self.crumbs_box.addWidget(self._crumb_arrow(len(crumbs) - 1, crumbs))
        history = getattr(self, "history", None)
        self.back_btn.setEnabled(connected and bool(history and history.can_back))
        self.fwd_btn.setEnabled(connected and bool(history and history.can_forward))
        self.up_btn.setEnabled(connected and History.parent(folder) is not None)
        self.filter.setEnabled(connected)

    def _crumb_arrow(self, index: int, crumbs) -> QToolButton:
        arrow = QToolButton()
        arrow.setText("›")
        arrow.setAutoRaise(True)
        arrow.setProperty("crumb", True)
        arrow.setToolTip(f"Carpetas en {crumbs[index][0]} · salta a otra sin subir")
        arrow.setAccessibleName(f"Carpetas en {crumbs[index][0]}")
        arrow.clicked.connect(lambda _=False, n=index, a=arrow: self.crumb_menu(n).exec(
            a.mapToGlobal(QPoint(0, a.height()))))
        return arrow

    def crumb_menu(self, index: int) -> QMenu:
        """Las carpetas del nivel del tramo `index` de la ruta; la del tramo siguiente va marcada. Si ese nivel
        no se ha leído, se pide y el menú se llena al llegar."""
        crumbs = breadcrumb(getattr(self, "_folder", ("root",)), self._names)
        level = crumbs[index][1]
        current = crumbs[index + 1][1] if index + 1 < len(crumbs) else None
        menu = QMenu(self)
        menu.setProperty("level", level)
        menu.setProperty("current", current)
        self._crumb_menus[level] = menu
        menu.destroyed.connect(lambda *_, k=level: self._crumb_menus.pop(k, None))
        self._fill_crumb_menu(menu)
        if level not in self._cache and self.c.is_connected:
            self.c.load_folder(level)
        return menu

    def _fill_crumb_menu(self, menu: QMenu) -> None:
        level, current = menu.property("level"), menu.property("current")
        menu.clear()
        rows = self._cache.get(tuple(level))
        if rows is None:
            loading = menu.addAction("Cargando…")
            loading.setEnabled(False)
            return
        folders = [r for r in rows if r.kind == "folder"]
        if not folders:
            empty = menu.addAction("(sin carpetas)")
            empty.setEnabled(False)
        for r in folders:
            action = menu.addAction(icon(_KIND_ICON.get(r.key[0], "folder")), r.name or r.uid)
            action.setCheckable(True)
            here = current is not None and tuple(r.key) == tuple(current)
            action.setChecked(here)
            if here:  # la carpeta por la que pasa la ruta, resaltada
                font = action.font()
                font.setBold(True)
                action.setFont(font)
            action.setToolTip(f"UID {r.uid}" if r.uid else r.name)
            action.triggered.connect(lambda _=False, k=r.key: self.navigate(tuple(k)))

    @in_bulk("contents")
    def _on_folder(self, key: tuple, rows) -> None:
        key = tuple(key)
        self._cache[key] = list(rows)
        for r in rows:
            if r.uid:
                self._names[r.uid] = r.name
        menu = self._crumb_menus.get(key)
        if menu is not None:
            self._fill_crumb_menu(menu)
        if key != getattr(self, "_folder", None):
            return  # otra carpeta (un desplegable de la ruta, o llegó tarde): queda en la caché
        # Actualizar en su lugar: se recuerda qué fila estaba elegida (por su clave) y el desplazamiento.
        previous = self._row(self.contents.currentRow()) if self.contents.selectionModel().selectedRows() else None
        keep_key = tuple(previous.key) if previous is not None and previous.key else None
        scroll = self.contents.verticalScrollBar().value()
        same_folder = bool(getattr(self, "_rows", None))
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
        stamp = datetime.now().strftime("%H:%M:%S")
        self.folder_status.setText(f"{len(rows)} {'elemento' if len(rows) == 1 else 'elementos'} · actualizado {stamp}")
        if same_folder:
            self._restore_selection(keep_key, scroll)
        if rows:
            self._contents_stack.setCurrentWidget(self.contents)
        else:
            what = {"root": "pozos", "well": "wellbores"}.get(key[0]) or {
                "log": "logs", "trajectory": "trayectorias", "mudLog": "mudLogs"}.get(key[1] if len(key) > 1 else "", "")
            self.contents_empty.setText(
                "El servidor no tiene pozos visibles para esta cuenta. Crea el primero con Nuevo ▸ Pozo."
                if key[0] == "root" else f"Esta carpeta no tiene {what}. Usa «Nuevo» para crear uno.")
            self._contents_stack.setCurrentWidget(self.contents_empty)
        self._apply_filter()

    def _restore_selection(self, keep_key: Optional[tuple], scroll: int) -> None:
        """Tras actualizar: la misma fila elegida (si sigue) y el mismo desplazamiento."""
        if keep_key is None:
            self.contents.verticalScrollBar().setValue(scroll)
            return
        view = self._view_item
        if view is not None and self._view_folder() == self._folder and not any(
                r.kind == "object" and r.uid == view.uid for r in self._rows):
            self._clear_view(f"«{view.name or view.uid}» ya no está en el servidor.")
        index = next((i for i, r in enumerate(self._rows) if r.key and tuple(r.key) == keep_key), None)
        if index is None:  # se borró (aquí o en otro equipo): el detalle queda vacío
            self.contents.clearSelection()
            self._select_data(None)
        else:
            self.contents.selectRow(index)  # vuelve a leer el detalle: también queda al día
        self.contents.verticalScrollBar().setValue(scroll)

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
        if kind == "error" and _missing(data):
            self._clear_view(f"«{item.name or item.uid}» ya no existe en el servidor.")
        elif kind == "error":
            self.viewer.show_error(data)
        elif kind == "log":
            self.viewer.show_log(data, keep_range=getattr(self, "_keep_range", False))
        elif kind == "trajectory":
            self.viewer.show_trajectory(*data)
        elif kind == "mudLog":
            self.viewer.show_mudlog(data)
        else:
            self.viewer.show_message(data)

    def _view_folder(self) -> Optional[tuple]:
        v = self._view_item
        return ("group", v.object_type, v.uid_well, v.uid_wellbore) if v is not None else None

    def _clear_view(self, message: str) -> None:
        """La Vista deja de mostrar (y de seguir) un objeto que ya no está o que ya no se mira."""
        self._follow_timer.stop()
        self.viewer.follow.blockSignals(True)
        self.viewer.follow.setChecked(False)
        self.viewer.follow.blockSignals(False)
        self._view_item = None
        self._view_curves = []
        self.viewer.show_message(message)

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
        """Ampliar: la gráfica ocupa el espacio de la carpeta; Esc o el botón lo deshacen."""
        self.contents_pane.setVisible(not on)
        if on:
            self.detail_toggle.setChecked(True)

    def _refresh_all(self) -> None:
        self.refresh_folder()

