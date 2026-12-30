"""
ui/main_window.py
Ventana Principal de Sentinel-WITSML Client.
Orquesta los paneles de Ingesta WITS0, Mapeo de Canales y Transmisión WITSML.
"""
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QTabWidget, QWidget, QVBoxLayout, QProgressDialog,
    QMessageBox, QMenuBar, QMenu
)
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QIcon, QKeySequence

from shared.app_metadata import APP_NAME, APP_VERSION
from ui.styles.density import DensityManager, DensityMetrics
from ui.styles.icons import AppIcon
from ui.styles.icon_provider import IconProvider
from ui.styles.theme_manager import ThemeManager
from ui.styles.tokens import ThemeTokens

from features.wits0_ingestion.presentation.connections_panel import ConnectionsPanel
from features.channel_mapping.presentation.mappings_panel import MappingsPanel
from features.witsml_transmission.presentation.witsml_panel import WitsmlPanel
from ui.system_info_panel import SystemInfoPanel
from shared.licensing.presentation.dialogs.license_activation_dialog import LicenseActivationDialog


class ShutdownWorker(QThread):
    finished_signal = Signal()

    def __init__(self, bridge_manager, transmission_service=None):
        super().__init__()
        self.bridge_manager = bridge_manager
        self.transmission_service = transmission_service

    def run(self):
        if self.bridge_manager and hasattr(self.bridge_manager, 'ingestion_service'):
            try:
                active_ids = list(getattr(self.bridge_manager.ingestion_service, '_active_connections', {}).keys())
                for cid in active_ids:
                    self.bridge_manager.ingestion_service.stop_connection(cid)
            except Exception:
                pass

        if self.transmission_service and hasattr(self.transmission_service, 'transport'):
            try:
                if hasattr(self.transmission_service.transport, 'close'):
                    self.transmission_service.transport.close()
            except Exception:
                pass

        self.finished_signal.emit()


class MainWindow(QMainWindow):
    """Ventana principal de la plataforma Sentinel WITSML Client v3.4.0."""

    def __init__(
        self,
        bridge_manager,
        mapping_service,
        transmission_service,
        witsml_config_repo,
        witsml_audit_repo,
        license_service=None,
        trajectory_service=None,
    ):
        super().__init__()
        self.bridge_manager = bridge_manager
        self.mapping_service = mapping_service
        self.transmission_service = transmission_service
        self.witsml_config_repo = witsml_config_repo
        self.witsml_audit_repo = witsml_audit_repo
        self.license_service = license_service
        self.trajectory_service = trajectory_service

        self.theme_manager = ThemeManager()
        self.density_manager = DensityManager()
        self._tokens = self.theme_manager.tokens
        self._density = self.density_manager.metrics
        self._is_safe_to_close = False

        self._setup_ui()
        self._setup_menu_bar()
        self._connect_signals()
        self.theme_manager.theme_changed.connect(self._apply_theme)
        self.density_manager.density_changed.connect(self._on_density_changed)
        self._apply_density(self._density)
        self._apply_theme(self._tokens)

    def _setup_ui(self):
        self.setWindowTitle(f"{APP_NAME} {APP_VERSION}")

        # La ventana nunca debe exceder el área útil de la pantalla. En
        # 1366x768 se inicia en modo compacto y deja margen para la barra de
        # tareas y los bordes del gestor de ventanas.
        screen = QApplication.primaryScreen()
        available = screen.availableGeometry() if screen is not None else None
        if available is not None:
            target_w = max(800, min(1180, available.width() - 48))
            target_h = max(520, min(820, available.height() - 48))
            min_w = min(960, max(760, available.width() - 40))
            min_h = min(600, max(480, available.height() - 40))
            self.setMinimumSize(min_w, min_h)
        else:
            target_w, target_h = 1180, 820
            self.setMinimumSize(960, 600)
        self.resize(target_w, target_h)

        central_widget = QWidget()
        self.setCentralWidget(central_widget)

        self._root_layout = QVBoxLayout(central_widget)
        self._root_layout.setContentsMargins(
            self._density.layout_margin,
            self._density.layout_margin,
            self._density.layout_margin,
            self._density.layout_margin,
        )
        self._root_layout.setSpacing(self._density.layout_spacing)

        self.tabs = QTabWidget()
        self._root_layout.addWidget(self.tabs)

        self.connections_panel = ConnectionsPanel(
            self.bridge_manager,
            self,
            license_service=self.license_service,
        )
        self.mappings_panel = MappingsPanel(
            self.mapping_service,
            self.bridge_manager,
            self,
            license_service=self.license_service,
        )
        self.witsml_panel = WitsmlPanel(
            config_repo=self.witsml_config_repo,
            audit_repo=self.witsml_audit_repo,
            transmission_service=self.transmission_service,
            bridge_manager=self.bridge_manager,
            mapping_service=self.mapping_service,
            license_service=self.license_service,
            trajectory_service=self.trajectory_service,
            parent=self
        )
        self.system_info_panel = SystemInfoPanel(
            self.license_service,
            parent=self,
        )
        self.system_info_panel.license_dialog_requested.connect(
            self._open_license_dialog
        )

        self.tabs.addTab(self.connections_panel, "Entradas WITS0")
        self.tabs.addTab(self.mappings_panel, "Mapeo de Canales")
        self.tabs.addTab(self.witsml_panel, "Envío WITSML")
        self.tabs.addTab(self.system_info_panel, "Sistema")

    def _setup_menu_bar(self):
        menu_bar = self.menuBar()

        # Menú Herramientas
        menu_tools = menu_bar.addMenu("&Herramientas")
        self.action_theme = menu_tools.addAction("Alternar Tema Claro / Oscuro")
        self.action_theme.setIcon(
            IconProvider.get_icon(AppIcon.SETTINGS, color=self._tokens.text_primary)
        )
        self.action_theme.triggered.connect(self._toggle_theme)

        self.action_density = menu_tools.addAction("Modo compacto")
        self.action_density.setCheckable(True)
        self.action_density.setChecked(self._density.is_compact)
        self.action_density.setIcon(
            IconProvider.get_icon(AppIcon.TOOLS_MENU, color=self._tokens.text_primary)
        )
        self.action_density.triggered.connect(self._toggle_density)

        # Menú Ayuda
        menu_help = menu_bar.addMenu("&Ayuda")
        self.action_view_help = menu_help.addAction("Ayuda de la vista actual")
        self.action_view_help.setShortcut(QKeySequence("F1"))
        self.action_view_help.setIcon(
            IconProvider.get_icon(AppIcon.HELP, color=self._tokens.text_primary)
        )
        self.action_view_help.triggered.connect(self._show_current_view_help)

        menu_help.addSeparator()
        self.action_license = menu_help.addAction("Licencia y Activación...")
        self.action_license.setIcon(
            IconProvider.get_icon(
                AppIcon.LOCK_LOCKED, color=self._tokens.text_primary
            )
        )
        self.action_license.triggered.connect(self._open_license_dialog)

    def _open_license_dialog(self):
        lic_svc = self.license_service
        if lic_svc is None and hasattr(self.transmission_service, 'license_service'):
            lic_svc = self.transmission_service.license_service

        if lic_svc:
            dlg = LicenseActivationDialog(lic_svc, parent=self)
            dlg.exec()
            for panel_name in (
                "mappings_panel",
                "witsml_panel",
                "system_info_panel",
            ):
                panel = getattr(self, panel_name, None)
                refresh = getattr(panel, "refresh_license_state", None)
                if callable(refresh):
                    refresh()
                elif panel_name == "system_info_panel":
                    refresh = getattr(panel, "refresh", None)
                    if callable(refresh):
                        refresh()
        else:
            QMessageBox.information(
                self,
                "Licencia",
                "El subsistema de licenciamiento opera en modo comunitario."
            )

    def _toggle_theme(self):
        if hasattr(self.theme_manager, 'toggle_theme'):
            self.theme_manager.toggle_theme()

    def _toggle_density(self, checked: bool) -> None:
        DensityManager.set_compact(bool(checked))

    def _on_density_changed(self, metrics: DensityMetrics) -> None:
        self._apply_density(metrics)
        ThemeManager.refresh_stylesheet()

    def _apply_density(self, metrics: DensityMetrics) -> None:
        self._density = metrics
        if hasattr(self, "_root_layout"):
            self._root_layout.setContentsMargins(
                metrics.layout_margin,
                metrics.layout_margin,
                metrics.layout_margin,
                metrics.layout_margin,
            )
            self._root_layout.setSpacing(metrics.layout_spacing)

        for panel_name in (
            "connections_panel",
            "mappings_panel",
            "witsml_panel",
            "system_info_panel",
        ):
            panel = getattr(self, panel_name, None)
            apply_density = getattr(panel, "apply_density", None)
            if callable(apply_density):
                apply_density(metrics)

        action = getattr(self, "action_density", None)
        if action is not None:
            action.blockSignals(True)
            action.setChecked(metrics.is_compact)
            action.blockSignals(False)

    def _show_current_view_help(self) -> None:
        view = self.tabs.currentWidget() if hasattr(self, "tabs") else None
        show_help = getattr(view, "show_context_help", None)
        if callable(show_help):
            show_help()
            return
        QMessageBox.information(
            self,
            "Ayuda",
            "Esta vista no tiene ayuda contextual disponible.",
        )

    def _apply_theme(self, tokens: ThemeTokens) -> None:
        self._tokens = tokens
        if not hasattr(self, "tabs"):
            return
        icons = (
            (0, AppIcon.NAV_CONNECTIONS),
            (1, AppIcon.NAV_MAPPINGS),
            (2, AppIcon.NAV_WITSML),
            (3, AppIcon.NAV_SYSTEM_INFO),
        )
        for index, icon_ref in icons:
            if index < self.tabs.count():
                self.tabs.setTabIcon(
                    index,
                    IconProvider.get_icon(icon_ref, color=tokens.text_secondary),
                )
        for action_name, icon_ref in (
            ("action_theme", AppIcon.SETTINGS),
            ("action_density", AppIcon.TOOLS_MENU),
            ("action_view_help", AppIcon.HELP),
            ("action_license", AppIcon.LOCK_LOCKED),
        ):
            action = getattr(self, action_name, None)
            if action is not None:
                action.setIcon(
                    IconProvider.get_icon(icon_ref, color=tokens.text_primary)
                )

    def _connect_signals(self):
        if hasattr(self.connections_panel, 'request_mapping_view'):
            self.connections_panel.request_mapping_view.connect(self.switch_to_mapping_tab)

    def switch_to_mapping_tab(self, conn_id: int):
        self.tabs.setCurrentWidget(self.mappings_panel)
        if hasattr(self.mappings_panel, 'set_active_connection'):
            self.mappings_panel.set_active_connection(conn_id)

    def closeEvent(self, event):
        if self._is_safe_to_close:
            event.accept()
            return

        event.ignore()

        if hasattr(self.witsml_panel, "shutdown"):
            self.witsml_panel.shutdown()

        if hasattr(self.witsml_panel, 'sender_worker') and self.witsml_panel.sender_worker:
            if self.witsml_panel.sender_worker.isRunning():
                self.witsml_panel.sender_worker.stop()
                self.witsml_panel.sender_worker.wait(1500)

        self.shutdown_progress = QProgressDialog(
            "Cerrando conexiones y liberando puertos...",
            None, 0, 0, self
        )
        self.shutdown_progress.setWindowTitle("Cierre Seguro - Sentinel")
        self.shutdown_progress.setWindowModality(Qt.WindowModal)
        self.shutdown_progress.setCancelButton(None)
        self.shutdown_progress.show()

        self.shutdown_worker = ShutdownWorker(self.bridge_manager, self.transmission_service)
        self.shutdown_worker.finished_signal.connect(self._on_shutdown_complete)
        self.shutdown_worker.start()

    def _on_shutdown_complete(self):
        if hasattr(self, 'shutdown_progress') and self.shutdown_progress:
            self.shutdown_progress.close()
        self._is_safe_to_close = True
        self.close()