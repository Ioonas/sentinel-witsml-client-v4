"""
features/witsml_transmission/presentation/witsml_panel.py
Driving Adapter: Panel Orquestador de Transmisión WITSML.
"""
from typing import Optional, Dict, Any, List
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QTabWidget, QMessageBox, QInputDialog,
    QFrame, QHBoxLayout, QProgressDialog, QApplication
)
from PySide6.QtCore import Qt, QThread

from features.witsml_transmission.ports.witsml_repository import (
    WitsmlConfigRepositoryPort, WitsmlAuditRepositoryPort
)
from features.witsml_transmission.application.transmission_service import TransmissionService
from features.witsml_transmission.domain.models import ServerTargetConfig
from features.witsml_transmission.presentation.views import (
    WitsmlTopBarWidget, WitsmlControlBarWidget,
    WitsmlChannelSelectorWidget, WitsmlServersContainerWidget,
    ServerCardWidget, SystemHealthWidget
)
from features.witsml_transmission.presentation.views.trajectory_panel_widget import (
    TrajectoryPanelWidget
)
from features.witsml_transmission.presentation.dialogs.event_console_dialog import EventConsoleDialog
from features.witsml_transmission.adapters.qt_transmission_workers import (
    MultiWitsmlSenderWorker, WitsmlRequestWorker
)
from features.channel_mapping.domain.catalogs import DEFAULT_WITS0_CATALOG
from shared.licensing.domain.models import SystemModule
from shared.presentation.dialogs.context_help_dialog import (
    ContextHelpDialog, HelpSection
)
from ui.styles.icon_provider import IconProvider
from ui.styles.icons import AppIcon
from ui.styles.theme_manager import ThemeManager
from ui.styles.tokens import ThemeTokens


class WitsmlPanel(QWidget):
    """Panel Orquestador de Envío WITSML conforme a la Arquitectura Hexagonal."""

    def __init__(
        self,
        config_repo: Optional[WitsmlConfigRepositoryPort] = None,
        audit_repo: Optional[WitsmlAuditRepositoryPort] = None,
        transmission_service: Optional[TransmissionService] = None,
        bridge_manager=None,
        parent=None,
        mapping_service=None,
        license_service=None,
        trajectory_service=None,
        **kwargs
    ):
        super().__init__(parent)
        self.config_repo = config_repo
        self.audit_repo = audit_repo
        self.trans_service = transmission_service
        self.transmission_service = transmission_service
        self.trajectory_service = (
            trajectory_service or kwargs.get("trajectory_service")
        )
        self.license_service = (
            license_service
            or getattr(transmission_service, "license_service", None)
        )
        self.theme_manager = ThemeManager()
        self._tokens: ThemeTokens = self.theme_manager.tokens

        bridge_ref = bridge_manager or kwargs.get('bridge') or kwargs.get('bridge_manager')
        self.bridge = bridge_ref
        self.bridge_manager = bridge_ref

        self.mapping_service = mapping_service or kwargs.get('mapping_service')

        # Control de estado y trabajadores asíncronos
        self.sender_worker: Optional[MultiWitsmlSenderWorker] = None
        self._active_workers: Dict[str, QThread] = {}
        self.console_dialog: Optional[EventConsoleDialog] = None
        self._is_transmitting = False
        self._unsaved_changes = False
        self._is_fetching_wells = False
        self._is_testing_connection = False
        self._test_progress: Optional[QProgressDialog] = None
        self._fetch_progress: Optional[QProgressDialog] = None
        self._current_loaded_profile_id: Optional[int] = None
        self._profile_selected_channels: Optional[list] = None
        self._profile_selected_tab: Optional[str] = None

        # Métricas acumuladas del panel (la barra de control espera lotes y cadencia)
        self._tx_batches = 0
        self._tx_errors = 0
        self._tx_latencies: list = []
        self._tx_cadence = 1.0

        self._setup_ui()
        self._wire_signals()
        self.theme_manager.theme_changed.connect(self._apply_theme)
        self.load_initial_data()
        self._apply_license_state()

    def _module_active(self, module: SystemModule) -> bool:
        if self.license_service is None:
            return True
        return self.license_service.is_module_active(module.value)

    @staticmethod
    def _mapping_field(mapping: Any, field_name: str, default: Any = "") -> Any:
        if isinstance(mapping, dict):
            return mapping.get(field_name, default)
        return getattr(mapping, field_name, default)

    @staticmethod
    def _normalize_code(raw_code: Any) -> str:
        if not raw_code:
            return ""
        digits = "".join(
            ch for ch in str(raw_code).replace(".", "").strip() if ch.isdigit()
        )
        return digits.zfill(4) if digits else ""

    def _selected_requires_uom_conversion(self, selected_mappings: List[Any]) -> bool:
        for mapping in selected_mappings:
            raw_code = self._normalize_code(self._mapping_field(mapping, "raw_mnemonic", ""))
            src_code = self._normalize_code(self._mapping_field(mapping, "source_raw_mnemonic", ""))
            eff_code = src_code if (src_code and src_code != "0000" and src_code != raw_code) else raw_code
            target_uom = str(self._mapping_field(mapping, "uom", "unitless") or "unitless").strip()
            cat_entry = DEFAULT_WITS0_CATALOG.get(eff_code, ("", "unitless"))
            native_uom = cat_entry[1] if isinstance(cat_entry, tuple) else "unitless"
            if target_uom and target_uom != native_uom and target_uom != "unitless":
                return True
        return False

    def _selected_requires_routing(self, selected_mappings: List[Any]) -> bool:
        for mapping in selected_mappings:
            raw_code = self._normalize_code(self._mapping_field(mapping, "raw_mnemonic", ""))
            src_code = self._normalize_code(self._mapping_field(mapping, "source_raw_mnemonic", ""))
            if src_code and src_code != "0000" and src_code != raw_code:
                return True
        return False

    def _apply_license_state(self) -> None:
        multi_server_enabled = self._module_active(SystemModule.MULTI_SERVER)
        if hasattr(self.servers_container, "set_optional_servers_enabled"):
            self.servers_container.set_optional_servers_enabled(multi_server_enabled)

    def refresh_license_state(self) -> None:
        """Hook invocado por MainWindow al cerrar el diálogo de licencia."""
        self._apply_license_state()
        if hasattr(self, "trajectory_panel"):
            self.trajectory_panel.refresh_license_state()

    def shutdown(self) -> None:
        """Espera a los workers propios antes de destruir la ventana."""
        if hasattr(self, "trajectory_panel"):
            self.trajectory_panel.shutdown()
        for worker in list(self._active_workers.values()):
            try:
                worker.wait(1000)
            except Exception:
                pass
        self._active_workers.clear()

    def _apply_theme(self, tokens: ThemeTokens) -> None:
        self._tokens = tokens
        if not hasattr(self, "tab_widget"):
            return
        tab_icons = (
            (0, AppIcon.NAV_WITSML),
            (1, AppIcon.NAV_MAPPINGS),
            (2, AppIcon.NAV_TRAJECTORY),
            (3, AppIcon.NAV_METRICS),
            (4, AppIcon.NAV_HEALTH),
        )
        for index, icon_ref in tab_icons:
            if index < self.tab_widget.count():
                self.tab_widget.setTabIcon(
                    index,
                    IconProvider.get_icon(icon_ref, color=tokens.text_secondary),
                )
        self.tab_widget.setStyleSheet("")

    def show_context_help(self) -> None:
        dialog = ContextHelpDialog(
            title="Ayuda: Transmisión WITSML",
            subtitle="Funciones de configuración, canales, trayectorias y monitoreo.",
            sections=self._help_sections(),
            parent=self,
        )
        dialog.exec()

    def _help_sections(self) -> list[HelpSection]:
        return [
            HelpSection(
                "Perfiles y origen WITS0",
                "La barra superior administra perfiles de entorno WITSML y la "
                "conexión WITS0 que alimenta la telemetría. Guarde los cambios "
                "del perfil antes de cambiar de entorno.",
                (
                    "Un perfil conserva URL, credenciales, TLS y offsets de servidor.",
                    "El origen WITS0 determina la telemetría disponible para mapear.",
                ),
            ),
            HelpSection(
                "Servidores WITSML",
                "Configure el servidor primario y, si la licencia lo permite, "
                "los servidores secundario e interno. Cada tarjeta permite probar "
                "el enlace, consultar pozos y ramas y asignar el log destino.",
                (
                    "El servidor primario es obligatorio para transmitir logs.",
                    "Los servidores secundario e interno requieren el módulo 'multi_server'.",
                    "Use 'Consultar pozos' para traer los UID desde el servidor.",
                ),
            ),
            HelpSection(
                "Canales para Envío",
                "Seleccione las curvas que se publicarán en el log WITSML. El "
                "mapeo debe tener mnemónico de salida y un único índice maestro "
                "por log.",
                (
                    "Revise los canales sin mnemónico antes de iniciar.",
                    "El índice puede ser de profundidad o de tiempo, no ambos.",
                ),
            ),
            HelpSection(
                "Trayectoria WITSML",
                "La pestaña 'Trayectoria WITSML' permite importar estaciones "
                "desde Excel o XML, consultar trayectorias existentes y enviar "
                "el objeto trajectory al servidor seleccionado.",
                (
                    "El módulo 'trajectory' debe estar activo en la licencia.",
                    "La trayectoria se normaliza a m, dega y dega/30m.",
                    "La validación exige MD creciente y UID únicos por estación.",
                ),
            ),
            HelpSection(
                "Control de transmisión y auditoría",
                "La barra inferior inicia o detiene el envío continuo. Las "
                "métricas muestran lotes, errores y latencia; la consola de "
                "eventos conserva la auditoría SOAP cuando está disponible.",
                (
                    "Verifique que todos los servidores tengan pozo, rama y log.",
                    "La transmisión paralela requiere el módulo 'multi_server'.",
                ),
            ),
        ]

    def _setup_ui(self):
        self._root_layout = QVBoxLayout(self)
        self._root_layout.setContentsMargins(10, 8, 10, 8)
        self._root_layout.setSpacing(6)

        # 1. Barra Superior Modular (Perfiles y Conexión WITS0)
        self.top_bar = WitsmlTopBarWidget(self)
        self._root_layout.addWidget(self.top_bar)

        # 2. Pestañas de Trabajo Centrales
        self.tab_widget = QTabWidget()

        # Pestaña 1: Servidores WITSML
        self.servers_container = WitsmlServersContainerWidget(
            self.audit_repo,
            self,
            license_service=self.license_service,
        )
        self.tab_widget.addTab(self.servers_container, "Servidores WITSML")

        # Pestaña 2: Selección de Canales
        self.channel_selector = WitsmlChannelSelectorWidget(self)
        self.tab_widget.addTab(self.channel_selector, "Canales para Envío")

        # Pestaña 3: Trayectoria WITSML
        self.trajectory_panel = TrajectoryPanelWidget(
            trajectory_service=self.trajectory_service,
            targets_provider=self.servers_container.get_active_targets,
            license_service=self.license_service,
            parent=self,
        )
        self.tab_widget.addTab(self.trajectory_panel, "Trayectoria WITSML")

        # Pestaña 4: Métricas de Servidores
        self.metrics_tab = QWidget()
        self._metrics_layout = QVBoxLayout(self.metrics_tab)
        self._metrics_layout.setContentsMargins(6, 6, 6, 6)
        self._metrics_layout.setSpacing(6)

        servers_frame = QFrame()
        self._servers_layout = QHBoxLayout(servers_frame)
        self._servers_layout.setContentsMargins(0, 0, 0, 0)
        self._servers_layout.setSpacing(6)

        self.server_cards = {
            'primary': ServerCardWidget('primary', "PRIMARIO", self),
            'secondary': ServerCardWidget('secondary', "SECUNDARIO", self),
            'internal': ServerCardWidget('internal', "INTERNO", self)
        }

        self._servers_layout.addWidget(self.server_cards['primary'])
        self._servers_layout.addWidget(self.server_cards['secondary'])
        self._servers_layout.addWidget(self.server_cards['internal'])

        self.server_cards['secondary'].setVisible(False)
        self.server_cards['internal'].setVisible(False)

        self._metrics_layout.addWidget(servers_frame)
        self._metrics_layout.addStretch()
        self.tab_widget.addTab(self.metrics_tab, "Métricas de Servidores")

        # Pestaña 5: Salud del Sistema
        self.health_view = SystemHealthWidget(self)
        self.tab_widget.addTab(self.health_view, "Salud del Sistema")

        self._apply_theme(self._tokens)
        self._root_layout.addWidget(self.tab_widget, 1)

        # 3. Barra Inferior de Control de Transmisión
        self.control_bar = WitsmlControlBarWidget(self)
        self._root_layout.addWidget(self.control_bar)

    def apply_density(self, metrics) -> None:
        self._root_layout.setContentsMargins(
            metrics.layout_margin,
            metrics.layout_margin,
            metrics.layout_margin,
            metrics.layout_margin,
        )
        self._root_layout.setSpacing(metrics.layout_spacing)
        self._metrics_layout.setContentsMargins(6, 6, 6, 6)
        self._metrics_layout.setSpacing(metrics.layout_spacing)
        self._servers_layout.setSpacing(metrics.layout_spacing)
        widgets = (
            self.top_bar,
            self.servers_container,
            self.channel_selector,
            self.trajectory_panel,
            self.health_view,
            self.control_bar,
        )
        for widget in widgets:
            apply_density = getattr(widget, "apply_density", None)
            if callable(apply_density):
                apply_density(metrics)
        for card in self.server_cards.values():
            apply_density = getattr(card, "apply_density", None)
            if callable(apply_density):
                apply_density(metrics)

    def _wire_signals(self):
        # TopBar
        self.top_bar.profile_selected.connect(self._on_profile_selected)
        self.top_bar.save_profile_requested.connect(self._save_current_profile)
        self.top_bar.new_profile_requested.connect(self._create_new_profile)
        self.top_bar.delete_profile_requested.connect(self._delete_current_profile)
        self.top_bar.connection_selected.connect(self._on_connection_selected)
        if hasattr(self.top_bar, "btn_help"):
            self.top_bar.btn_help.clicked.connect(self.show_context_help)

        # ServersContainer
        self.servers_container.fetch_data_requested.connect(self._on_fetch_server_data)
        self.servers_container.test_connection_requested.connect(self._on_test_server_connection)
        self.servers_container.well_changed.connect(self._on_well_changed)
        self.servers_container.field_mutated.connect(self._mark_dirty)
        self.servers_container.field_mutated.connect(self._update_metrics_visibility)

        # ChannelSelector y Subpestañas Centrales
        self.channel_selector.tab_selected_signal.connect(self._load_channels_for_tab)
        self.channel_selector.channels_changed.connect(self._mark_dirty)
        self.tab_widget.currentChanged.connect(self._on_central_tab_changed)

        # ControlBar
        self.control_bar.toggle_transmission_requested.connect(self._toggle_transmission)
        self.control_bar.open_console_requested.connect(self._open_event_console)

        # Puente de Telemetría WITS0
        bridge = getattr(self, 'bridge', None)
        if bridge:
            if hasattr(bridge, 'data_received_signal'):
                bridge.data_received_signal.connect(self._on_telemetry_received)
            if hasattr(bridge, 'connections_updated_signal'):
                bridge.connections_updated_signal.connect(self._reload_connections)

    # -------------------------------------------------------------------------
    # Slot Público de Sincronización Reactiva con MappingsPanel
    # -------------------------------------------------------------------------
    def on_mappings_updated(self, connection_id: int):
        """
        Recibe la notificación de persistencia desde MappingsPanel y actualiza
        las pestañas y canales si corresponden a la conexión activa.
        """
        curr_cid = self.top_bar.get_current_connection_id()
        if not curr_cid or int(curr_cid) != int(connection_id):
            return

        self._refresh_mappings_for_active_connection(preserve_current=True)

    def _on_central_tab_changed(self, tab_index: int):
        """Sincroniza datos dependientes al abrir las pestañas de trabajo."""
        if tab_index == 1:  # Pestaña "Canales para Envío"
            self._refresh_mappings_for_active_connection(preserve_current=True)
        elif tab_index == 2:  # Pestaña "Trayectoria WITSML"
            if hasattr(self, "trajectory_panel"):
                self.trajectory_panel.refresh_targets()

    def _refresh_mappings_for_active_connection(self, preserve_current: bool = True):
        """Consulta y actualiza las pestañas de mapeo persistidas en el selector de envío."""
        curr_cid = self.top_bar.get_current_connection_id() if hasattr(self, 'top_bar') else None
        
        # Si la barra superior no tiene selección, buscar la primera conexión existente
        if not curr_cid and hasattr(self.bridge, 'get_all_connections'):
            conns = self.bridge.get_all_connections()
            if conns:
                curr_cid = conns[0].get('id') if isinstance(conns[0], dict) else getattr(conns[0], 'id', None)
                if curr_cid and hasattr(self.top_bar, 'populate_connections'):
                    self.top_bar.populate_connections(conns, active_cid=curr_cid)

        if not curr_cid:
            if hasattr(self, 'channel_selector'):
                self.channel_selector.populate_tabs([])
            return

        ms = self.mapping_service or getattr(self.parent(), 'mapping_service', None)
        tabs = []
        if ms:
            try:
                tabs = ms.get_tabs(int(curr_cid))
            except Exception:
                tabs = []

        if not tabs:
            tabs = ["General"]

        if hasattr(self, 'channel_selector') and self.channel_selector:
            target_tab = None if preserve_current else self._profile_selected_tab
            self.channel_selector.populate_tabs(
                tabs,
                current_tab=target_tab,
                preserve_current=preserve_current,
            )
            current_tab = self.channel_selector.cbo_tabs.currentText().strip()
            if current_tab:
                self._load_channels_for_tab(current_tab)
            
    # -------------------------------------------------------------------------
    # Carga Inicial de Datos
    # -------------------------------------------------------------------------
    def load_initial_data(self):
        self._reload_connections()
        self._reload_profiles()

    def _reload_connections(self):
        conns = []
        if hasattr(self.bridge, 'get_all_connections'):
            conns = self.bridge.get_all_connections()
        self.top_bar.populate_connections(conns)

    def _reload_profiles(self):
        if hasattr(self.config_repo, 'get_all_profiles'):
            configs = self.config_repo.get_all_profiles()
        elif hasattr(self.config_repo, 'get_all'):
            configs = self.config_repo.get_all()
        else:
            configs = []

        profiles_list = [
            {'id': c.get('id'), 'name': c.get('name') or f"Entorno #{c.get('id')}"}
            if isinstance(c, dict) else
            {'id': getattr(c, 'id'), 'name': getattr(c, 'name', f"Entorno #{getattr(c, 'id', '')}")}
            for c in configs
        ]
        self.top_bar.populate_profiles(profiles_list)
        if profiles_list:
            self._load_profile_data(profiles_list[0]['id'])

    def _on_profile_selected(self, profile_id: int):
        try:
            profile_id = int(profile_id)
        except (ValueError, TypeError):
            # Compatibilidad con barras antiguas que emitían el nombre del perfil.
            profile_id = self.top_bar.get_current_profile_id()
            if profile_id is None:
                return

        if self._unsaved_changes:
            res = QMessageBox.question(
                self, "Cambios sin Guardar",
                "El perfil actual tiene modificaciones pendientes.\n¿Desea guardarlas?",
                QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Save
            )
            if res == QMessageBox.Save:
                self._save_current_profile()
            elif res == QMessageBox.Cancel:
                old_pid = getattr(self, '_current_loaded_profile_id', None)
                if old_pid:
                    self.top_bar.cbo_profiles.blockSignals(True)
                    idx = self.top_bar.cbo_profiles.findData(old_pid)
                    if idx >= 0:
                        self.top_bar.cbo_profiles.setCurrentIndex(idx)
                    self.top_bar.cbo_profiles.blockSignals(False)
                return

        self._current_loaded_profile_id = profile_id
        self._load_profile_data(profile_id)

    def _load_profile_data(self, profile_id: int):
        if hasattr(self.config_repo, 'get_profile_by_id'):
            cfg = self.config_repo.get_profile_by_id(profile_id)
        elif hasattr(self.config_repo, 'get_by_id'):
            cfg = self.config_repo.get_by_id(profile_id)
        else:
            cfg = None

        if not cfg:
            return

        conn_id = None
        if isinstance(cfg, dict):
            primary_data = {
                'url': cfg.get('url', ''),
                'username': cfg.get('username', ''),
                'password': cfg.get('password', ''),
                'server_type': cfg.get('server_type', 'RN'),
                'ssl_version': cfg.get('ssl_version', 'TLS v1.2'),
                'verify_tls': bool(cfg.get('verify_tls', 1)),
                'uid_well': cfg.get('uid_well', cfg.get('well_uid', '')),
                'name_well': cfg.get('name_well', cfg.get('well_name', '')),
                'uid_wellbore': cfg.get('uid_wellbore', cfg.get('wellbore_uid', '')),
                'name_wellbore': cfg.get('name_wellbore', cfg.get('wellbore_name', '')),
                'uid_log': cfg.get('uid_log', cfg.get('log_uid', '')),
                'log_name': cfg.get('log_name', ''),
                'offset': float(cfg.get('offset', cfg.get('offset_val', 0.0)) or 0.0),
            }
            secondary_data = {
                'enabled': bool(cfg.get('enable_secondary', cfg.get('sec_enabled', 0))),
                'url': cfg.get('sec_url', ''),
                'username': cfg.get('sec_user', ''),
                'password': cfg.get('sec_pass', ''),
                'server_type': cfg.get('sec_server_type', cfg.get('sec_type', 'RN')),
                'ssl_version': cfg.get('sec_ssl_version', 'TLS v1.2'),
                'verify_tls': bool(cfg.get('sec_verify_tls', 1)),
                'uid_well': cfg.get('sec_uid_well', cfg.get('sec_well_uid', '')),
                'name_well': cfg.get('sec_name_well', cfg.get('sec_well_name', '')),
                'uid_wellbore': cfg.get('sec_uid_wellbore', cfg.get('sec_wellbore_uid', '')),
                'name_wellbore': cfg.get('sec_name_wellbore', cfg.get('sec_wellbore_name', '')),
                'uid_log': cfg.get('sec_uid_log', cfg.get('sec_log_uid', '')),
                'log_name': cfg.get('sec_log_name', ''),
                'offset': float(cfg.get('sec_offset', cfg.get('sec_offset_val', 0.0)) or 0.0),
            }
            internal_data = {
                'enabled': bool(cfg.get('enable_internal', cfg.get('int_enabled', 0))),
                'url': cfg.get('int_url', ''),
                'username': cfg.get('int_user', ''),
                'password': cfg.get('int_pass', ''),
                'server_type': cfg.get('int_server_type', cfg.get('int_type', 'RN')),
                'ssl_version': cfg.get('int_ssl_version', 'TLS v1.2'),
                'verify_tls': bool(cfg.get('int_verify_tls', 1)),
                'uid_well': cfg.get('int_uid_well', cfg.get('int_well_uid', '')),
                'name_well': cfg.get('int_name_well', cfg.get('int_well_name', '')),
                'uid_wellbore': cfg.get('int_uid_wellbore', cfg.get('int_wellbore_uid', '')),
                'name_wellbore': cfg.get('int_name_wellbore', cfg.get('int_wellbore_name', '')),
                'uid_log': cfg.get('int_uid_log', cfg.get('int_log_uid', '')),
                'log_name': cfg.get('int_log_name', ''),
                'offset': float(cfg.get('int_offset', cfg.get('int_offset_val', 0.0)) or 0.0),
            }
            self._profile_selected_channels = cfg.get('selected_channels')
            self._profile_selected_tab = cfg.get('tab_name') or 'General'
            self.servers_container.set_all_servers_data({
                'primary': primary_data,
                'secondary': secondary_data,
                'internal': internal_data
            })
            conn_id = cfg.get('connection_id')
        else:
            payload = getattr(cfg, 'settings_payload', {})
            self.servers_container.set_all_servers_data(payload.get('servers', {}))
            self._profile_selected_channels = payload.get('selected_channels')
            self._profile_selected_tab = payload.get('tab_name') or 'General'
            conn_id = payload.get('connection_id')

        if conn_id:
            conns = self.bridge.get_all_connections() if hasattr(self.bridge, 'get_all_connections') else []
            self.top_bar.populate_connections(conns, active_cid=conn_id)
            self._on_connection_selected(conn_id)

        self._update_metrics_visibility()
        self._unsaved_changes = False
        self.top_bar.set_dirty(False)

    def _mark_dirty(self):
        self._unsaved_changes = True
        self.top_bar.set_dirty(True)

    def _on_connection_selected(self, connection_id: int):
        if not connection_id:
            self.channel_selector.populate_tabs([])
            return

        self._refresh_mappings_for_active_connection(preserve_current=False)

    def _load_channels_for_tab(self, tab_name: str):
        conn_id = self.top_bar.get_current_connection_id() if hasattr(self, 'top_bar') else None
        if not conn_id:
            return

        ms = self.mapping_service or getattr(self.parent(), 'mapping_service', None)
        if not ms or not tab_name:
            return

        mappings = ms.get_mappings_for_tab(conn_id, tab_name)
        # La selección guardada pertenece a una pestaña concreta; en las demás
        # se respeta el flag `enabled` de cada mapeo.
        preselected = (
            self._profile_selected_channels
            if tab_name == self._profile_selected_tab
            else None
        )
        self.channel_selector.populate_channels(
            mappings,
            preselected_codes=preselected,
        )

    # -------------------------------------------------------------------------
    # Acciones CRUD de Perfil
    # -------------------------------------------------------------------------
    def _save_current_profile(self):
        pid = self.top_bar.get_current_profile_id()
        if not pid:
            return

        profile_name = self.top_bar.cbo_profiles.currentText().replace(" *", "").strip()
        servers = self.servers_container.get_all_servers_data()
        p = servers.get('primary', {})
        s = servers.get('secondary', {})
        i = servers.get('internal', {})

        current_tab = ""
        if hasattr(self, 'channel_selector') and self.channel_selector:
            current_tab = self.channel_selector.cbo_tabs.currentText().strip()
        selected_channels = []
        if hasattr(self, 'channel_selector') and self.channel_selector:
            selected_channels = self.channel_selector.get_selected_channels()

        self._profile_selected_tab = current_tab or 'General'
        self._profile_selected_channels = list(selected_channels)

        data = {
            'id': pid,
            'name': profile_name,
            'connection_id': self.top_bar.get_current_connection_id(),
            'tab_name': current_tab or 'General',
            'selected_channels': selected_channels,
            'url': p.get('url', ''),
            'username': p.get('username', ''),
            'password': p.get('password', ''),
            'server_type': p.get('server_type', 'RN'),
            'ssl_version': p.get('ssl_version', 'TLS v1.2'),
            'verify_tls': 1 if p.get('verify_tls', True) else 0,
            'uid_well': p.get('uid_well', ''),
            'name_well': p.get('name_well', ''),
            'uid_wellbore': p.get('uid_wellbore', ''),
            'name_wellbore': p.get('name_wellbore', ''),
            'uid_log': p.get('uid_log', ''),
            'offset': p.get('offset', 0.0),
            'enable_secondary': 1 if s.get('enabled') else 0,
            'sec_url': s.get('url', ''),
            'sec_user': s.get('username', ''),
            'sec_pass': s.get('password', ''),
            'sec_server_type': s.get('server_type', 'RN'),
            'sec_ssl_version': s.get('ssl_version', 'TLS v1.2'),
            'sec_verify_tls': 1 if s.get('verify_tls', True) else 0,
            'sec_uid_well': s.get('uid_well', ''),
            'sec_name_well': s.get('name_well', ''),
            'sec_uid_wellbore': s.get('uid_wellbore', ''),
            'sec_name_wellbore': s.get('name_wellbore', ''),
            'sec_uid_log': s.get('uid_log', ''),
            'sec_offset': s.get('offset', 0.0),
            'enable_internal': 1 if i.get('enabled') else 0,
            'int_url': i.get('url', ''),
            'int_user': i.get('username', ''),
            'int_pass': i.get('password', ''),
            'int_server_type': i.get('server_type', 'RN'),
            'int_ssl_version': i.get('ssl_version', 'TLS v1.2'),
            'int_verify_tls': 1 if i.get('verify_tls', True) else 0,
            'int_uid_well': i.get('uid_well', ''),
            'int_name_well': i.get('name_well', ''),
            'int_uid_wellbore': i.get('uid_wellbore', ''),
            'int_name_wellbore': i.get('name_wellbore', ''),
            'int_uid_log': i.get('uid_log', ''),
            'int_offset': i.get('offset', 0.0)
        }

        if hasattr(self.config_repo, 'save_profile'):
            self.config_repo.save_profile(data, pid)
        elif hasattr(self.config_repo, 'save'):
            self.config_repo.save(data)

        self._unsaved_changes = False
        self.top_bar.set_dirty(False)
        QMessageBox.information(self, "WITSML", f"Perfil '{profile_name}' guardado correctamente.")

    def _create_new_profile(self):
        name, ok = QInputDialog.getText(self, "Nuevo Perfil WITSML", "Nombre del entorno:")
        if ok and name.strip():
            new_data = {
                'name': name.strip(),
                'connection_id': self.top_bar.get_current_connection_id(),
                'url': 'http://127.0.0.1:8080/witsml/services/store',
                'server_type': 'RN',
                'ssl_version': 'TLS v1.2',
                'selected_channels': [],
                'tab_name': 'General',
            }
            if hasattr(self.config_repo, 'save_profile'):
                self.config_repo.save_profile(new_data)
            elif hasattr(self.config_repo, 'save'):
                self.config_repo.save(new_data)

            self._reload_profiles()

    def _delete_current_profile(self):
        pid = self.top_bar.get_current_profile_id()
        if not pid:
            return
        if QMessageBox.question(self, "Eliminar Perfil", "¿Desea eliminar el perfil actual?") == QMessageBox.Yes:
            if hasattr(self.config_repo, 'delete_profile'):
                self.config_repo.delete_profile(pid)
            elif hasattr(self.config_repo, 'delete'):
                self.config_repo.delete(pid)
            self._reload_profiles()

    # -------------------------------------------------------------------------
    # Consultas Asíncronas (Pozos, Ramas y Conexión)
    # -------------------------------------------------------------------------
    def _probe_connection_for_dialog(self, target_cfg: ServerTargetConfig):
        """Preserva el mensaje real y el contexto TLS para el diagnóstico."""
        ok, message, data = self.trans_service.probe_connection(target_cfg)
        payload = dict(data or {})
        payload["success"] = bool(ok)
        payload["message"] = message
        payload.setdefault("server_name", target_cfg.display_name)
        payload.setdefault("url", target_cfg.url)
        payload.setdefault("ssl_protocol", target_cfg.ssl_version)
        payload.setdefault("verify_tls", bool(target_cfg.verify_tls))
        return ok, payload

    def _on_test_server_connection(self, server_key: str, srv_data: dict):
        if self._is_testing_connection:
            return

        url = (srv_data.get('url') or '').strip()
        if not url:
            QMessageBox.warning(self, "URL Requerida", f"Ingrese una URL válida para {server_key.upper()}.")
            return

        self._is_testing_connection = True
        self.servers_container.set_loading_state(server_key, True)

        display_name = srv_data.get('name_well') or f"Servidor {server_key.upper()}"
        self._test_progress = QProgressDialog(
            f"Probando enlace con {display_name}\nEndpoint: {url}",
            "Cancelar", 0, 0, self
        )
        self._test_progress.setWindowTitle("Prueba de Conexión")
        self._test_progress.setWindowModality(Qt.WindowModal)
        self._test_progress.setMinimumDuration(0)
        self._test_progress.show()
        QApplication.processEvents()

        target_cfg = ServerTargetConfig(
            key=str(server_key),
            display_name=display_name,
            url=url,
            username=srv_data.get('username', ''),
            password=srv_data.get('password', ''),
            server_type=srv_data.get('server_type', 'RN'),
            ssl_version=srv_data.get('ssl_version', 'TLS v1.2'),
            verify_tls=bool(srv_data.get('verify_tls', True))
        )

        worker_key = f"test_{server_key}"
        worker = WitsmlRequestWorker(self._probe_connection_for_dialog, target_cfg, parent=self)
        self._active_workers[worker_key] = worker

        self._test_progress.canceled.connect(lambda: self._cancel_test_worker(worker_key, server_key))
        worker.finished_signal.connect(
            lambda ok, data, sk=str(server_key), wk=worker_key: self._on_test_finished(sk, ok, data, wk)
        )
        worker.start()

    def _cancel_test_worker(self, worker_key: str, server_key: str = ""):
        self._is_testing_connection = False
        if server_key:
            self.servers_container.set_loading_state(server_key, False)
        if worker_key in self._active_workers:
            w = self._active_workers.pop(worker_key)
            w.quit()
            w.wait(200)

        if self._test_progress:
            self._test_progress.close()
            self._test_progress = None

    def _on_test_finished(self, server_key: str, ok: bool, data: Any, worker_key: str):
        self._is_testing_connection = False
        self.servers_container.set_loading_state(server_key, False)

        if self._test_progress:
            self._test_progress.close()
            self._test_progress = None
            QApplication.processEvents()

        if worker_key in self._active_workers:
            w = self._active_workers.pop(worker_key)
            w.quit()
            w.wait(200)

        try:
            from features.witsml_transmission.presentation.dialogs.connection_test_dialog import WitsmlConnectionTestDialog
            dialog_data = data if isinstance(data, dict) else {'success': ok, 'error': str(data)}
            dlg = WitsmlConnectionTestDialog(server_key.upper(), dialog_data, self)
            dlg.exec()
        except Exception as e:
            QMessageBox.critical(self, "Error de Interfaz", f"No se pudo desplegar el diagnóstico:\n{e}")

    def _on_fetch_server_data(self, server_key: str, srv_data: dict):
        if self._is_fetching_wells:
            return

        url = (srv_data.get('url') or '').strip()
        if not url:
            QMessageBox.warning(self, "URL Requerida", f"Ingrese una URL válida para {server_key.upper()}.")
            return

        self._is_fetching_wells = True
        self.servers_container.set_loading_state(server_key, True)

        display_name = srv_data.get('name_well') or f"Servidor {server_key.upper()}"
        self._fetch_progress = QProgressDialog(
            f"Consultando pozos en {display_name}\nEndpoint: {url}",
            "Cancelar", 0, 0, self
        )
        self._fetch_progress.setWindowTitle("Obteniendo Pozos")
        self._fetch_progress.setWindowModality(Qt.WindowModal)
        self._fetch_progress.setMinimumDuration(0)
        self._fetch_progress.show()
        QApplication.processEvents()

        target_cfg = ServerTargetConfig(
            key=str(server_key),
            display_name=display_name,
            url=url,
            username=srv_data.get('username', ''),
            password=srv_data.get('password', ''),
            server_type=srv_data.get('server_type', 'RN'),
            ssl_version=srv_data.get('ssl_version', 'TLS v1.2'),
            verify_tls=bool(srv_data.get('verify_tls', True))
        )

        worker_key = f"fetch_{server_key}"
        worker = WitsmlRequestWorker(self.trans_service.fetch_wells, target_cfg, parent=self)
        self._active_workers[worker_key] = worker

        self._fetch_progress.canceled.connect(lambda: self._cancel_fetch_worker(worker_key, server_key))
        worker.finished_signal.connect(
            lambda ok, data, sk=str(server_key), wk=worker_key: self._on_fetch_finished(sk, ok, data, wk)
        )
        worker.start()

    def _cancel_fetch_worker(self, worker_key: str, server_key: str = ""):
        self._is_fetching_wells = False
        if server_key:
            self.servers_container.set_loading_state(server_key, False)
        if worker_key in self._active_workers:
            w = self._active_workers.pop(worker_key)
            w.quit()
            w.wait(200)

        if self._fetch_progress:
            self._fetch_progress.close()
            self._fetch_progress = None

    def _on_fetch_finished(self, server_key: str, ok: bool, data: Any, worker_key: str):
        """Cierra el progreso y puebla los pozos recuperados."""
        self._is_fetching_wells = False
        self.servers_container.set_loading_state(server_key, False)

        from PySide6.QtWidgets import QApplication

        progress = getattr(self, '_fetch_progress', None)
        self._fetch_progress = None
        if progress is not None:
            try:
                progress.canceled.disconnect()
            except Exception:
                pass
            progress.close()
            progress.deleteLater()
            QApplication.processEvents()

        if worker_key in self._active_workers:
            w = self._active_workers.pop(worker_key)
            w.quit()
            w.wait(200)

        if ok and isinstance(data, list):
            self.servers_container.update_server_wells(server_key, data)
            if data:
                first_name = str(data[0].get('name', '')).strip()
                first_uid = str(data[0].get('uid', '')).strip()
                # populate_wells emite well_changed, que dispara la consulta de ramas.
                QMessageBox.information(
                    self,
                    "Consulta Exitosa",
                    f"Se recuperaron {len(data)} pozo(s) del servidor {server_key.upper()}.\n\n"
                    f"Pozo activo: {first_name} [UID: {first_uid}]"
                )
            else:
                QMessageBox.information(
                    self,
                    "Consulta Exitosa",
                    f"La consulta al servidor {server_key.upper()} fue exitosa, pero no se encontraron pozos registrados."
                )
        else:
            err_msg = str(data) if data else "El servidor no devolvió pozos o se agotó el tiempo de espera."
            QMessageBox.warning(
                self, 
                "Falla de Consulta", 
                f"No se pudo consultar el servidor {server_key.upper()}:\n{err_msg}"
            )
            
    def _on_well_changed(self, server_key: str, uid_well: str, name_well: str):
        if uid_well:
            self._fetch_wellbores_for_server(server_key, uid_well)

    def _fetch_wellbores_for_server(self, server_key: str, uid_well: str):
        if not uid_well:
            return

        srv_data = self.servers_container.get_all_servers_data().get(server_key, {})
        url = (srv_data.get('url') or '').strip()
        if not url:
            return

        target_cfg = ServerTargetConfig(
            key=str(server_key),
            display_name=srv_data.get('name_well', 'Servidor'),
            url=url,
            username=srv_data.get('username', ''),
            password=srv_data.get('password', ''),
            server_type=srv_data.get('server_type', 'RN'),
            ssl_version=srv_data.get('ssl_version', 'TLS v1.2'),
            verify_tls=bool(srv_data.get('verify_tls', True)),
            uid_well=str(uid_well)
        )

        worker_key = f"fetch_wb_{server_key}"
        worker = WitsmlRequestWorker(self.trans_service.fetch_wellbores, target_cfg, str(uid_well), parent=self)
        self._active_workers[worker_key] = worker
        worker.finished_signal.connect(
            lambda ok, data, sk=str(server_key), wk=worker_key: self._on_fetch_wellbores_finished(sk, ok, data, wk)
        )
        worker.start()

    def _on_fetch_wellbores_finished(self, server_key: str, ok: bool, data: Any, worker_key: str):
        if worker_key in self._active_workers:
            w = self._active_workers.pop(worker_key)
            w.quit()
            w.wait(200)

        if ok and isinstance(data, list):
            self.servers_container.update_server_wellbores(server_key, data)

    # -------------------------------------------------------------------------
    # Control de Transmisión Concurrente
    # -------------------------------------------------------------------------
    def _toggle_transmission(self):
        if self._is_transmitting:
            self._stop_transmission()
        else:
            self._start_transmission()

    def _start_transmission(self):
        """Valida rigurosamente la configuración e inicia el worker de despacho continuo WITSML."""
        # 1. Obtener servidores habilitados desde el contenedor
        targets: List[ServerTargetConfig] = []
        if hasattr(self.servers_container, 'get_active_targets'):
            targets = self.servers_container.get_active_targets()
        else:
            # Fallback manual inspeccionando las tarjetas
            for key in ["primary", "secondary", "internal"]:
                card = getattr(self.servers_container, f"card_{key}", None)
                if card:
                    data = card.get_data()
                    if data.get("enabled") and data.get("url"):
                        targets.append(ServerTargetConfig(
                            key=key,
                            display_name=card.lbl_title.text() if hasattr(card, 'lbl_title') else key,
                            url=data.get("url", "").strip(),
                            username=data.get("username", "").strip(),
                            password=data.get("password", "").strip(),
                            server_type=data.get("server_type", "RN"),
                            ssl_version=data.get("ssl_version", "TLS v1.2"),
                            verify_tls=bool(data.get("verify_tls", True)),
                            offset=float(data.get("offset", 0.0) or 0.0),
                            uid_well=data.get("uid_well", "") or getattr(card, "current_well_uid", ""),
                            name_well=data.get("name_well", "") or "Well",
                            uid_wellbore=data.get("uid_wellbore", "") or "Wellbore",
                            name_wellbore=data.get("name_wellbore", "") or "Wellbore",
                            uid_log=data.get("uid_log", "") or "Log",
                            name_log=data.get("name_log", data.get("log_name", "")),
                            enabled=True
                        ))

        if not targets:
            return QMessageBox.warning(
                self,
                "Configuración Incompleta",
                "No hay ningún servidor WITSML habilitado con URL válida.\n\n"
                "Verifique que la casilla 'Habilitar Servidor' esté marcada y que la URL "
                "del servidor esté configurada."
            )

        # 2. Validar que los servidores activos cuenten con pozo, rama y log
        for t in targets:
            if not t.uid_well or not t.uid_wellbore:
                return QMessageBox.warning(
                    self,
                    "Faltan Datos de Pozo",
                    f"El servidor [{t.display_name}] no tiene asignado un Pozo o Rama (Wellbore).\n\n"
                    "Presione 'Consultar pozos' o ingrese los identificadores manualmente antes de transmitir."
                )
            if not str(t.uid_log or "").strip():
                return QMessageBox.warning(
                    self,
                    "Falta Log WITSML",
                    f"El servidor [{t.display_name}] no tiene asignado un UID de Log.\n\n"
                    "Seleccione o cree un log en la configuración del servidor antes de transmitir."
                )

        # 3. Obtener canales seleccionados para envío
        selected_mappings = []
        if hasattr(self, 'channel_selector') and self.channel_selector:
            selected_mappings = self.channel_selector.get_selected_mappings()

        if not selected_mappings:
            return QMessageBox.warning(
                self,
                "Sin Canales para Envío",
                "No se ha seleccionado ninguna curva para transmitir.\n\n"
                "Vaya a la pestaña 'Canales para Envío' y marque las casillas "
                "de los canales que desea enviar al servidor WITSML."
            )

        # 3.b Validar que cada curva tenga mnemónico WITSML de salida
        invalid_channels = [
            m for m in selected_mappings
            if not str(getattr(m, 'witsml_channel', '') if not isinstance(m, dict) else m.get('witsml_channel', '')).strip()
        ]
        if invalid_channels:
            return QMessageBox.warning(
                self,
                "Curvas Incompletas",
                f"{len(invalid_channels)} canal(es) seleccionado(s) no tienen mnemónico WITSML.\n\n"
                "Complete el mapeo antes de iniciar la transmisión."
            )

        # 3.c Un log WITSML tiene un único tipo de índice maestro.
        def _role(mapping, field_name):
            if isinstance(mapping, dict):
                return mapping.get(field_name, "")
            return getattr(mapping, field_name, "")

        depth_indexes = [m for m in selected_mappings if _role(m, 'depth_index') == 'Present']
        time_indexes = [
            m for m in selected_mappings
            if _role(m, 'time_index') in ('Date Time', 'Present')
        ]
        if not depth_indexes and not time_indexes:
            return QMessageBox.warning(
                self,
                "Falta Índice Maestro",
                "La selección no contiene un índice de profundidad ni de tiempo.\n\n"
                "Marque al menos una curva como índice maestro antes de transmitir."
            )
        if depth_indexes and time_indexes:
            return QMessageBox.warning(
                self,
                "Índices Incompatibles",
                "No se puede transmitir un log con índice de profundidad y de tiempo a la vez.\n\n"
                "Deje activo un solo tipo de índice maestro."
            )

        # 3.d Verificar capacidades premium de la licencia antes de abrir el worker.
        needs_multi_server = (
            len(targets) > 1
            or any(
                str(getattr(target, "key", "primary") or "primary").strip().lower()
                in {"secondary", "internal"}
                for target in targets
            )
        )
        if needs_multi_server and not self._module_active(SystemModule.MULTI_SERVER):
            return QMessageBox.warning(
                self,
                "Módulo Multi-Servidor no licenciado",
                "El uso de servidores secundario/interno o la transmisión a más de "
                "un servidor requiere el módulo 'multi_server' activo en su licencia.\n\n"
                "Deshabilite los servidores secundario/interno o active una licencia "
                "que incluya transmisión multi-servidor.",
            )
        if (
            not self._module_active(SystemModule.UOM_CONVERSION)
            and self._selected_requires_uom_conversion(selected_mappings)
        ):
            return QMessageBox.warning(
                self,
                "Conversión UOM no licenciada",
                "La selección contiene canales con conversión dimensional de unidades.\n\n"
                "Active una licencia que incluya 'uom_conversion' o use las unidades "
                "nativas del catálogo WITS0.",
            )
        if (
            not self._module_active(SystemModule.ADVANCED_ROUTING)
            and self._selected_requires_routing(selected_mappings)
        ):
            return QMessageBox.warning(
                self,
                "Re-enrutamiento no licenciado",
                "La selección contiene canales con re-enrutamiento físico.\n\n"
                "Active una licencia que incluya 'advanced_routing' o retire el "
                "re-enrutamiento antes de transmitir.",
            )

        # 4. Obtener conexión activa de telemetría WITS0
        conn_id = self.top_bar.get_current_connection_id() if hasattr(self, 'top_bar') else None
        if not conn_id and hasattr(self.bridge, 'get_all_connections'):
            conns = self.bridge.get_all_connections()
            if conns:
                conn_id = conns[0].get('id') if isinstance(conns[0], dict) else getattr(conns[0], 'id', 1)

        # 5. Congelar interfaz (Transmission Lock)
        if hasattr(self.top_bar, 'set_controls_enabled'):
            self.top_bar.set_controls_enabled(False)
        if hasattr(self.servers_container, 'set_editing_enabled'):
            self.servers_container.set_editing_enabled(False)

        # 6. Iniciar Worker de Transmisión Concurrente
        self._tx_batches = 0
        self._tx_errors = 0
        self._tx_latencies = []
        self._tx_cadence = 1.0

        self.sender_worker = MultiWitsmlSenderWorker(
            transmission_service=self.trans_service,
            targets=targets,
            selected_channels=selected_mappings,
            cadence_seconds=self._tx_cadence,
            connection_id=int(conn_id or 0),
            license_service=self.license_service,
            parent=self
        )

        self.sender_worker.packet_sent_signal.connect(self._on_packet_sent)
        self.sender_worker.metrics_signal.connect(self.on_metrics_received)
        self.sender_worker.error_signal.connect(self._on_transmission_error)
        self.sender_worker.finished.connect(self._on_transmission_finished)
        self.sender_worker.start()

        self._is_transmitting = True
        self.control_bar.set_transmitting_state(True, len(targets))
        self.control_bar.set_status_text(f"TRANSMITIENDO ({len(targets)} servidores activos)")
        
    def _stop_transmission(self):
        worker = self.sender_worker
        if worker:
            worker.stop()
            if not worker.wait(2000):
                # El hilo puede estar dentro de un POST SOAP con timeout largo.
                # Se conserva la referencia y se espera a que emita `finished`;
                # así no se permite arrancar un segundo emisor en paralelo.
                self.control_bar.set_status_text("DETENIENDO TRANSMISIÓN...")
                return
            self.sender_worker = None
        self._on_transmission_finished()

    def _on_transmission_finished(self):
        worker = self.sender_worker
        if worker is not None and not worker.isRunning():
            self.sender_worker = None
        self._is_transmitting = False
        self.control_bar.set_transmitting_state(False)
        self.top_bar.set_controls_enabled(True)
        self.servers_container.set_editing_enabled(True)

    def _on_packet_sent(self, server_key: str, status_code: int, latency_ms: float, success: bool):
        if success:
            self._tx_batches += 1
        else:
            self._tx_errors += 1

        self._tx_latencies.append(float(latency_ms or 0.0))
        if len(self._tx_latencies) > 50:
            self._tx_latencies.pop(0)
        avg_latency = sum(self._tx_latencies) / len(self._tx_latencies) if self._tx_latencies else -1.0
        self.control_bar.update_metrics(self._tx_batches, self._tx_cadence, avg_latency)

    def _on_transmission_error(self, server_key: str, message: str):
        if hasattr(self, 'health_view') and hasattr(self.health_view, 'audit'):
            self.health_view.audit.append_event(server_key, "ERROR", message)

    def on_metrics_received(self, target: str, ok_cnt: int, warn_cnt: int, rows_cnt: int, lat_ms: float, buf: int, last_ts: str, depth: str):
        card = getattr(self, 'server_cards', {}).get(target)
        if card:
            card.update_metrics(
                bool(ok_cnt > 0 and warn_cnt == 0),
                lat_ms,
                ok_cnt,
                warn_cnt,
                f"{rows_cnt} curvas | idx {depth or '--'} | buf {buf}",
            )

        if hasattr(self, 'health_view') and hasattr(self.health_view, 'audit'):
            if warn_cnt > 0:
                self.health_view.audit.append_event(
                    target, "WARN", f"SOAP WITSML con advertencias/errores - Latencia: {lat_ms:.0f} ms"
                )
            elif lat_ms > 0 or ok_cnt > 0:
                self.health_view.audit.append_event(
                    target, "OK", f"SOAP 1.1 UpdateInStore ({lat_ms:.0f} ms, {rows_cnt} curvas)"
                )

    def _on_telemetry_received(self, conn_id: int, data_dict: dict):
        active_cid = self.top_bar.get_current_connection_id()
        if str(conn_id) != str(active_cid):
            return

        # 1. Encolar en el emisor de red si está transmitiendo
        if self._is_transmitting and self.sender_worker:
            self.sender_worker.enqueue_telemetry(data_dict)

        # 2. Actualizar inmediatamente la visualización en vivo de Canales para Envío
        if hasattr(self, 'channel_selector') and self.channel_selector:
            # Si el selector tiene un método de actualización ligera de telemetría:
            if hasattr(self.channel_selector, 'update_live_values'):
                self.channel_selector.update_live_values(data_dict)
                
    def _open_event_console(self):
        """Abre la consola de auditoría inyectándole el repositorio de eventos."""
        if self.console_dialog is None:
            self.console_dialog = EventConsoleDialog(self.audit_repo, self)
        self.console_dialog.show()
        self.console_dialog.raise_()
        self.console_dialog.activateWindow()

    def _update_metrics_visibility(self):
        servers = self.servers_container.get_all_servers_data()
        sec_active = bool(servers.get('secondary', {}).get('enabled', False))
        int_active = bool(servers.get('internal', {}).get('enabled', False))

        if hasattr(self, 'server_cards') and self.server_cards:
            if 'secondary' in self.server_cards:
                self.server_cards['secondary'].setVisible(sec_active)
                if hasattr(self.server_cards['secondary'], 'set_active'):
                    self.server_cards['secondary'].set_active(sec_active)

            if 'internal' in self.server_cards:
                self.server_cards['internal'].setVisible(int_active)
                if hasattr(self.server_cards['internal'], 'set_active'):
                    self.server_cards['internal'].set_active(int_active)