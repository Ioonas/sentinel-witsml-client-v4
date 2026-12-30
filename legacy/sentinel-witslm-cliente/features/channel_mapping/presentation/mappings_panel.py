"""
features/channel_mapping/presentation/mappings_panel.py
Driving Adapter: Panel Orquestador de Mapeo de Canales WITS0 -> WITSML.
Ensambla componentes visuales especializados (TopBar, StatusBanner, ActionBar)
y gestiona el ciclo de vida de pestañas, telemetría y persistencia reactiva.
Alineado estrictamente con el sistema de diseño Industrial Slate y QtAwesome.
"""
from typing import Optional, List, Dict
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton,
    QTabWidget, QMessageBox, QFileDialog, QInputDialog
)
from PySide6.QtCore import Qt, QEvent, Signal
from PySide6.QtGui import QKeySequence, QShortcut

from ui.styles.icons import AppIcon
from ui.styles.icon_provider import IconProvider
from ui.styles.theme_manager import ThemeManager
from ui.styles.tokens import ThemeTokens

from features.channel_mapping.domain.models import ChannelMapping
from features.channel_mapping.domain.catalogs import DEFAULT_WITS0_CATALOG
from features.channel_mapping.domain.service_profiles import (
    list_available_profiles, get_service_profile_channels, resolve_wits_metadata
)
from features.channel_mapping.adapters.file_mapping_storage import FileMappingStorageAdapter
from features.channel_mapping.presentation.state.live_channel_buffer import LiveChannelBuffer
from features.channel_mapping.presentation.menus.channel_context_menu import ChannelContextMenuHandler
from features.channel_mapping.presentation.views import (
    ChannelTableView, MappingTopBarWidget, MappingStatusBannerWidget, MappingActionBarWidget
)
from features.channel_mapping.presentation.dialogs import (
    MappingWizardDialog, RoutingConfigDialog, NewTabDialog, UomConversionDialog
)
from shared.licensing.domain.models import SystemModule
from shared.presentation.dialogs.context_help_dialog import (
    ContextHelpDialog, HelpSection
)


class MappingsPanel(QWidget):
    """
    Panel Orquestador de Mapeo de Canales WITS0 -> WITSML.
    Emite 'mappings_updated' para sincronizar paneles consumidores (ej. Envío WITSML).
    """
    mappings_updated = Signal(int)  # connection_id

    def __init__(
        self,
        mapping_service,
        bridge_manager,
        parent=None,
        db_manager=None,
        license_service=None,
    ):
        super().__init__(parent)
        self.mapping_service = mapping_service
        self.bridge = bridge_manager
        self.db = db_manager or getattr(bridge_manager, 'db', None)
        self.license_service = (
            license_service
            or getattr(mapping_service, "license_service", None)
        )
        self.file_storage = FileMappingStorageAdapter()

        self.theme_manager = ThemeManager()
        self._tokens: ThemeTokens = self.theme_manager.tokens

        self.active_connection_id: Optional[int] = None
        self.telemetry_buffer = LiveChannelBuffer(max_history=30)
        self.context_menu_handler = ChannelContextMenuHandler(self)
        self._unsaved_changes = False
        self._switching_tab_internally = False

        self._setup_ui()
        self._wire_signals()
        self.load_connections()
        self._apply_theme(self._tokens)
        self.theme_manager.theme_changed.connect(self._apply_theme)

    def _module_active(self, module: SystemModule) -> bool:
        if self.license_service is None:
            return True
        return self.license_service.is_module_active(module.value)

    def _warn_module_required(self, module: SystemModule, action: str) -> None:
        QMessageBox.warning(
            self,
            "Módulo no licenciado",
            f"{action} requiere el módulo '{module.value}' activo en su licencia.",
        )

    def refresh_license_state(self) -> None:
        """Hook para refrescar el estado visual tras activar una licencia."""
        self.update()

    def _setup_ui(self):
        self._root_layout = QVBoxLayout(self)
        self._root_layout.setContentsMargins(10, 8, 10, 8)
        self._root_layout.setSpacing(6)

        # 1. Barra Superior Modular (Conexiones y Filtro)
        self.top_bar = MappingTopBarWidget(self)
        self._root_layout.addWidget(self.top_bar)

        # 2. TabWidget Central de Pestañas Operativas
        self.tab_widget = QTabWidget()
        self.tab_widget.setTabsClosable(True)
        self.tab_widget.setMovable(True)
        self.tab_widget.setUsesScrollButtons(True)
        self.tab_widget.setElideMode(Qt.ElideRight)

        tab_bar = self.tab_widget.tabBar()
        tab_bar.setExpanding(False)
        tab_bar.setDrawBase(False)
        tab_bar.installEventFilter(self)
        tab_bar.tabBarDoubleClicked.connect(self._on_tab_double_clicked)
        tab_bar.tabMoved.connect(self._on_tab_moved)
        self.tab_widget.tabCloseRequested.connect(self._close_tab)

        # Botón contiguo "+" en la cabecera (sin emojis, usando AppIcon.ACTION_ADD)
        corner_container = QWidget()
        corner_layout = QHBoxLayout(corner_container)
        corner_layout.setContentsMargins(0, 0, 8, 0)
        corner_layout.setSpacing(0)

        self.btn_add_tab_corner = QPushButton()
        self.btn_add_tab_corner.setToolTip("Crear nueva pestaña operativa")
        self.btn_add_tab_corner.setFixedSize(28, 24)
        self.btn_add_tab_corner.clicked.connect(self._add_tab)
        corner_layout.addWidget(self.btn_add_tab_corner)
        self.tab_widget.setCornerWidget(corner_container, Qt.TopRightCorner)

        self._root_layout.addWidget(self.tab_widget, 1)

        # 3. Franja Inferior Modular de Estado
        self.status_banner = MappingStatusBannerWidget(self)
        self._root_layout.addWidget(self.status_banner)

        # 4. Barra Inferior Modular de Acciones
        self.action_bar = MappingActionBarWidget(self)
        self._root_layout.addWidget(self.action_bar)

        # Atajos de Teclado
        QShortcut(QKeySequence("Ctrl+N"), self, self._add_empty_row)
        QShortcut(QKeySequence(Qt.Key_Insert), self, self._add_empty_row)
        QShortcut(QKeySequence("Ctrl+S"), self, self.save_current_tab_mappings)
        QShortcut(QKeySequence("Ctrl+F"), self, self.top_bar.set_focus_to_filter)

    def apply_density(self, metrics) -> None:
        self._root_layout.setContentsMargins(
            metrics.layout_margin,
            metrics.layout_margin,
            metrics.layout_margin,
            metrics.layout_margin,
        )
        self._root_layout.setSpacing(metrics.layout_spacing)
        self.btn_add_tab_corner.setFixedSize(
            metrics.help_button_width, metrics.help_button_height
        )
        for widget in (self.top_bar, self.status_banner, self.action_bar):
            apply_density = getattr(widget, "apply_density", None)
            if callable(apply_density):
                apply_density(metrics)

    def _wire_signals(self):
        # Conexiones de la TopBar
        self.top_bar.connection_changed.connect(self._on_connection_selected)
        self.top_bar.filter_changed.connect(self._on_filter_changed)
        if hasattr(self.top_bar, "btn_help"):
            self.top_bar.btn_help.clicked.connect(self.show_context_help)

        # Conexiones de la ActionBar
        self.action_bar.wizard_requested.connect(self._open_mapping_wizard)
        self.action_bar.add_channel_requested.connect(self._add_empty_row)
        self.action_bar.delete_selected_requested.connect(self._delete_selected_from_button)
        self.action_bar.apply_profile_requested.connect(self._apply_service_profile)
        self.action_bar.import_requested.connect(self._import_file)
        self.action_bar.export_requested.connect(self._export_file)
        self.action_bar.save_requested.connect(self.save_current_tab_mappings)

        # Conexiones del Menú Contextual
        self.context_menu_handler.set_index_role_requested.connect(self._on_set_index_role)
        self.context_menu_handler.open_routing_requested.connect(self._on_open_routing)
        self.context_menu_handler.clear_routing_requested.connect(self._on_clear_routing)
        self.context_menu_handler.delete_rows_requested.connect(self._on_delete_rows)
        self.context_menu_handler.convert_uom_requested.connect(self._on_convert_uom_requested)
        self.context_menu_handler.reset_uom_requested.connect(self._on_reset_uom_requested)
        self.context_menu_handler.set_offset_requested.connect(self._on_set_offset_requested)
        self.context_menu_handler.clear_offset_requested.connect(self._on_clear_offset_requested)

        # Señales del Puente de Telemetría
        if hasattr(self.bridge, 'data_received_signal'):
            self.bridge.data_received_signal.connect(self._on_live_telemetry_received)
        if hasattr(self.bridge, 'connections_updated_signal'):
            self.bridge.connections_updated_signal.connect(self.load_connections)

    def _on_filter_changed(self, query: str, mode: int):
        table = self._get_current_table()
        if table and hasattr(table, 'apply_filter'):
            table.apply_filter(
                query, mode,
                get_history_cb=self.telemetry_buffer.get_history,
                has_channel_cb=self.telemetry_buffer.has_channel
            )

    # -------------------------------------------------------------------------
    # Guardia de Cambios (Dirty State Guard)
    # -------------------------------------------------------------------------
    def eventFilter(self, obj, event):
        if obj == self.tab_widget.tabBar() and event.type() == QEvent.MouseButtonPress:
            if self._unsaved_changes and not self._switching_tab_internally:
                target_idx = self.tab_widget.tabBar().tabAt(event.pos())
                if target_idx != -1 and target_idx != self.tab_widget.currentIndex():
                    res = QMessageBox.question(
                        self,
                        "Cambios Pendientes",
                        "Hay modificaciones sin guardar en la pestaña actual.\n¿Desea guardarlas antes de cambiar?",
                        QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel,
                        QMessageBox.Save
                    )
                    if res == QMessageBox.Save:
                        self.save_current_tab_mappings()
                    elif res == QMessageBox.Discard:
                        self._set_dirty_state(False)
                        self.reload_tabs()
                    else:
                        return True
        return super().eventFilter(obj, event)

    def _mark_dirty(self):
        self._set_dirty_state(True)
        self._update_status_banner()

    def _set_dirty_state(self, dirty: bool):
        self._unsaved_changes = dirty
        self.action_bar.set_dirty(dirty)

    def has_unsaved_changes(self) -> bool:
        return self._unsaved_changes

    # -------------------------------------------------------------------------
    # Carga y Selección de Conexión
    # -------------------------------------------------------------------------
    def load_connections(self):
        if self._unsaved_changes:
            return

        conns = []
        if hasattr(self.bridge, 'get_all_connections'):
            conns = self.bridge.get_all_connections()
        elif self.db and hasattr(self.db, 'get_connections'):
            conns = self.db.get_connections()

        self.top_bar.populate_connections(conns, self.active_connection_id)
        cid = self.top_bar.get_current_connection_id()

        if cid is not None:
            if self.active_connection_id != cid:
                self.active_connection_id = cid
            self.reload_tabs()
        elif conns:
            first_id = conns[0].get('id') if isinstance(conns[0], dict) else getattr(conns[0], 'id', 1)
            self.active_connection_id = first_id
            self.top_bar.set_current_connection(first_id)
            self.reload_tabs()

    def set_active_connection(self, conn_id: int):
        self.top_bar.set_current_connection(conn_id)
        self.active_connection_id = conn_id
        self.reload_tabs()

    def _on_connection_selected(self, new_cid: int):
        if not new_cid:
            return

        if self._unsaved_changes and self.active_connection_id and new_cid != self.active_connection_id:
            res = QMessageBox.question(
                self,
                "Cambios Pendientes",
                "Hay modificaciones sin guardar en la conexión actual.\n"
                "¿Desea guardarlas antes de cambiar a otra conexión?",
                QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel,
                QMessageBox.Save
            )
            if res == QMessageBox.Save:
                self.save_current_tab_mappings()
            elif res == QMessageBox.Cancel:
                self.top_bar.set_current_connection(self.active_connection_id)
                return
            else:
                self._set_dirty_state(False)

        self.active_connection_id = new_cid
        self.telemetry_buffer.clear()
        self.reload_tabs()

    # -------------------------------------------------------------------------
    # Gestión de Pestañas
    # -------------------------------------------------------------------------
    def reload_tabs(self):
        """Carga y renderiza las pestañas operativas usando iconos QtAwesome sin emojis."""
        self.tab_widget.blockSignals(True)
        self.tab_widget.clear()

        if not self.active_connection_id:
            self.tab_widget.blockSignals(False)
            if hasattr(self.status_banner, 'clear_badges'):
                self.status_banner.clear_badges()
            return

        tab_names = []
        try:
            if self.mapping_service:
                tab_names = self.mapping_service.get_tabs(self.active_connection_id)
            elif self.db and hasattr(self.db, 'get_connection_tabs'):
                tab_names = self.db.get_connection_tabs(self.active_connection_id)
        except Exception:
            tab_names = []

        if not tab_names:
            tab_names = ["General"]
            try:
                if self.mapping_service and hasattr(self.mapping_service, 'save_tabs'):
                    self.mapping_service.save_tabs(self.active_connection_id, tab_names)
                elif self.db and hasattr(self.db, 'save_connection_tabs'):
                    self.db.save_connection_tabs(self.active_connection_id, tab_names)
            except Exception:
                pass

        folder_icon = IconProvider.get_icon(AppIcon.FOLDER_OPEN, color=self._tokens.border_focus)

        for name in tab_names:
            table = ChannelTableView(self)
            table.context_menu_requested.connect(
                lambda pos, rows, t=table: self.context_menu_handler.exec_menu(pos, rows, t)
            )
            table.delete_requested.connect(self._on_delete_rows)
            if hasattr(table, 'user_modified'):
                table.user_modified.connect(self._mark_dirty)
            elif hasattr(table, 'mapping_edited'):
                table.mapping_edited.connect(self._mark_dirty)

            mappings = []
            try:
                if self.mapping_service:
                    mappings = self.mapping_service.get_mappings_for_tab(self.active_connection_id, name)
                elif self.db and hasattr(self.db, 'get_mappings'):
                    mappings = self.db.get_mappings(self.active_connection_id, name)
            except Exception:
                mappings = []

            if hasattr(table, 'populate_mappings'):
                table.populate_mappings(mappings, self.telemetry_buffer.get_history)
            else:
                table.setRowCount(len(mappings))
                for r, m in enumerate(mappings):
                    m_dict = m if isinstance(m, dict) else m.__dict__
                    table.render_mapping_row(r, m_dict)

            # Nombre limpio con icono vectorial de carpeta
            self.tab_widget.addTab(table, folder_icon, str(name).strip())

        self.tab_widget.blockSignals(False)
        self.tab_widget.setCurrentIndex(0)
        self._set_dirty_state(False)

        try:
            filter_mode = self.top_bar.filter_group.checkedId() if hasattr(self.top_bar, 'filter_group') else 0
            self._on_filter_changed(self.top_bar.txt_filter.text(), filter_mode)
        except Exception:
            pass

        self._update_status_banner()

    def _get_current_table(self) -> Optional[ChannelTableView]:
        w = self.tab_widget.currentWidget()
        return w if isinstance(w, ChannelTableView) else None

    def _on_tab_moved(self, from_idx: int, to_idx: int):
        if not self.active_connection_id:
            return
        tabs = [self.tab_widget.tabText(i).strip() for i in range(self.tab_widget.count())]
        if self.mapping_service:
            self.mapping_service.save_tabs(self.active_connection_id, tabs)
        elif self.db:
            self.db.save_connection_tabs(self.active_connection_id, tabs)
        self.mappings_updated.emit(self.active_connection_id)

    def _on_tab_double_clicked(self, index: int):
        if index < 0 or not self.active_connection_id:
            return

        old_name = self.tab_widget.tabText(index).strip()
        current_tabs = self.mapping_service.get_tabs(self.active_connection_id) if self.mapping_service else []

        dlg = NewTabDialog(existing_tabs=current_tabs, parent=self, is_rename=True)
        if hasattr(dlg, 'txt_name'):
            dlg.txt_name.setText(old_name)

        if dlg.exec():
            new_name = dlg.get_tab_name()
            if new_name and new_name != old_name:
                ok = False
                if self.mapping_service:
                    ok = self.mapping_service.rename_tab(self.active_connection_id, old_name, new_name)
                elif self.db:
                    ok = self.db.rename_connection_tab(self.active_connection_id, old_name, new_name)

                if ok:
                    folder_icon = IconProvider.get_icon(AppIcon.FOLDER_OPEN, color=self._tokens.border_focus)
                    self.tab_widget.setTabIcon(index, folder_icon)
                    self.tab_widget.setTabText(index, new_name)
                    self.mappings_updated.emit(self.active_connection_id)
                else:
                    QMessageBox.warning(self, "Error", f"No se pudo renombrar la pestaña a '{new_name}'.")

    def _add_tab(self):
        if not self.active_connection_id:
            return QMessageBox.warning(self, "Aviso", "Seleccione una conexión activa primero.")

        current_tabs = self.mapping_service.get_tabs(self.active_connection_id) if self.mapping_service else []
        dlg = NewTabDialog(existing_tabs=current_tabs, parent=self)
        if dlg.exec():
            name = dlg.get_tab_name()
            if name and name not in current_tabs:
                current_tabs.append(name)
                if self.mapping_service:
                    self.mapping_service.save_tabs(self.active_connection_id, current_tabs)
                elif self.db:
                    self.db.save_connection_tabs(self.active_connection_id, current_tabs)
                self.reload_tabs()
                for idx in range(self.tab_widget.count()):
                    if self.tab_widget.tabText(idx).strip() == name:
                        self.tab_widget.setCurrentIndex(idx)
                        break
                self.mappings_updated.emit(self.active_connection_id)

    def _close_tab(self, index: int):
        tab_name = self.tab_widget.tabText(index).strip()
        if QMessageBox.question(self, "Cerrar Pestaña", f"¿Eliminar la pestaña '{tab_name}' y todos sus mapeos?") == QMessageBox.Yes:
            if self.mapping_service:
                self.mapping_service.delete_tab(self.active_connection_id, tab_name)
            elif self.db:
                self.db.delete_connection_tab(self.active_connection_id, tab_name)
            self.reload_tabs()
            self.mappings_updated.emit(self.active_connection_id)

    # -------------------------------------------------------------------------
    # Persistencia y Notificación Externa
    # -------------------------------------------------------------------------
    def save_current_tab_mappings(self):
        table = self._get_current_table()
        if not table or not self.active_connection_id:
            return

        current_idx = self.tab_widget.currentIndex()
        if current_idx < 0:
            return
        tab_name = self.tab_widget.tabText(current_idx).strip()

        if hasattr(table, 'extract_mappings_from_view'):
            mappings = table.extract_mappings_from_view(self.active_connection_id, tab_name)
        else:
            mappings = []
            for r in range(table.rowCount()):
                it_code = table.item(r, 0)
                it_src = table.item(r, 1)
                it_mnem = table.item(r, 2)
                it_uom = table.item(r, 3)
                it_desc = table.item(r, 4)
                role = it_mnem.data(Qt.UserRole + 2) if it_mnem else "none"
                mappings.append(ChannelMapping(
                    id=None,
                    connection_id=self.active_connection_id,
                    tab_name=tab_name,
                    raw_mnemonic=it_code.text().strip() if it_code else "0000",
                    source_raw_mnemonic=it_src.text().strip() if it_src else None,
                    witsml_channel=it_mnem.text().strip() if it_mnem else "",
                    uom=it_uom.text().strip() if it_uom else "unitless",
                    description=it_desc.text().strip() if it_desc else "",
                    depth_index="Present" if role == "depth" else "Not Present",
                    time_index="Present" if role == "time" else "Not Present"
                ))

        if self.mapping_service:
            self.mapping_service.save_tab_mappings(self.active_connection_id, tab_name, mappings)
        elif self.db:
            self.db.delete_mappings_by_tab(self.active_connection_id, tab_name)
            for m in mappings:
                self.db.save_mapping({
                    'connection_id': m.connection_id,
                    'tab_name': m.tab_name,
                    'raw_mnemonic': m.raw_mnemonic,
                    'source_raw_mnemonic': m.source_raw_mnemonic,
                    'witsml_channel': m.witsml_channel,
                    'uom': m.uom,
                    'description': m.description,
                    'offset': float(getattr(m, 'offset', 0.0) or 0.0),
                    'depth_index': m.depth_index,
                    'time_index': m.time_index,
                    'is_index': 1 if (m.depth_index == "Present" or m.time_index == "Present") else 0,
                    'enabled': getattr(m, 'enabled', 1)
                })

        self._set_dirty_state(False)
        self.mappings_updated.emit(self.active_connection_id)
        QMessageBox.information(self, "Mapeo Guardado", f"Mapeos de '{tab_name}' guardados exitosamente.")

    # -------------------------------------------------------------------------
    # Actualización del Banner de Estado Modular
    # -------------------------------------------------------------------------
    def _update_status_banner(self):
        """Actualiza los distintivos inferiores y métricas usando la tabla de la pestaña activa."""
        table = self._get_current_table()
        if not table:
            if hasattr(self.status_banner, 'clear'):
                self.status_banner.clear()
            return

        total = table.rowCount()
        routed = 0
        live = 0
        depth_channels = []
        time_channel = None

        for r in range(total):
            it_code = table.item(r, 0)
            it_src = table.item(r, 1)
            it_mnem = table.item(r, 2)
            it_uom = table.item(r, 3)
            it_spark = table.item(r, 5)
            if not it_code:
                continue

            code = it_code.text().strip()
            src = it_src.text().strip() if it_src else ""
            if src and src != code and src != "-":
                routed += 1

            # Detección de telemetría activa en celda o búfer
            hist = it_spark.data(Qt.UserRole) if it_spark else None
            if hist and isinstance(hist, (list, tuple)) and len(hist) > 0:
                live += 1
            elif hasattr(self, 'telemetry_buffer') and self.telemetry_buffer.has_channel(code):
                live += 1

            if it_mnem:
                role = it_mnem.data(Qt.UserRole + 2)
                clean_u = it_uom.text().strip() if it_uom else ""
                if role == "depth":
                    depth_channels.append((code, it_mnem.text(), clean_u))
                elif role == "time":
                    time_channel = (code, it_mnem.text(), clean_u)

        self.status_banner.update_metrics(total, routed, live)
        self.status_banner.update_depth_badge(depth_channels)
        self.status_banner.update_time_badge(time_channel)

    # -------------------------------------------------------------------------
    # Acciones de Canales y Menús
    # -------------------------------------------------------------------------
    def _on_set_index_role(self, rows, role: str):
        """Maneja la asignación de rol sobre la tabla activa asegurando consistencia cromática."""
        table = self._get_current_table()
        if not table:
            return

        if isinstance(rows, (list, tuple)):
            target_row = rows[0] if rows else -1
        else:
            target_row = int(rows)

        if target_row < 0 or target_row >= table.rowCount():
            return

        table.set_index_role(target_row, role)
        self._update_status_banner()
        self._mark_dirty()

    def _on_open_routing(self, row: int):
        if not self._module_active(SystemModule.ADVANCED_ROUTING):
            self._warn_module_required(
                SystemModule.ADVANCED_ROUTING,
                "Configurar re-enrutamiento físico",
            )
            return
        table = self._get_current_table()
        if not table:
            return

        it_code = table.item(row, 0)
        it_src = table.item(row, 1)
        it_mnem = table.item(row, 2)
        if not it_code or not it_mnem:
            return

        target_code = it_code.text().strip().zfill(4)
        curr_src = it_src.text().strip() if it_src else ""
        mnem_str = it_mnem.text().strip()

        existing_sources = []
        for r in range(table.rowCount()):
            if r != row:
                s_item = table.item(r, 1)
                c_item = table.item(r, 0)
                if s_item and s_item.text().strip():
                    existing_sources.append(s_item.text().strip())
                elif c_item:
                    existing_sources.append(c_item.text().strip())

        active_signals = self.telemetry_buffer.get_all_active_signals()
        dlg = RoutingConfigDialog(
            target_code=target_code,
            mnemonic=mnem_str,
            parent=self,
            existing_tab_sources=existing_sources,
            available_channels=active_signals
        )

        if dlg.exec():
            new_src = dlg.get_rerouted_source() if hasattr(dlg, 'get_rerouted_source') else dlg.get_selected_source()
            if hasattr(table, 'apply_routing'):
                table.apply_routing(row, new_src, target_code, mnem_str)
            else:
                if it_src:
                    it_src.setText(new_src or target_code)
                table.render_mapping_row(row, {
                    'raw_mnemonic': target_code,
                    'source_raw_mnemonic': new_src,
                    'witsml_mnemonic': mnem_str,
                    'uom': table.item(row, 3).text() if table.item(row, 3) else 'unitless',
                    'description': table.item(row, 4).text() if table.item(row, 4) else '',
                    'is_depth': it_mnem.data(Qt.UserRole + 2) == 'depth',
                    'is_time': it_mnem.data(Qt.UserRole + 2) == 'time'
                })
            self._mark_dirty()

    def _on_clear_routing(self, rows: list):
        table = self._get_current_table()
        if not table:
            return

        if hasattr(table, 'clear_routing'):
            table.clear_routing(rows)
        else:
            for r in rows:
                it_code = table.item(r, 0)
                it_src = table.item(r, 1)
                if it_code and it_src:
                    code = it_code.text().strip()
                    it_src.setText(code)
                    it_m = table.item(r, 2)
                    table.render_mapping_row(r, {
                        'raw_mnemonic': code,
                        'source_raw_mnemonic': None,
                        'witsml_mnemonic': it_m.text() if it_m else '',
                        'uom': table.item(r, 3).text() if table.item(r, 3) else 'unitless',
                        'description': table.item(r, 4).text() if table.item(r, 4) else '',
                        'is_depth': it_m.data(Qt.UserRole + 2) == 'depth' if it_m else False,
                        'is_time': it_m.data(Qt.UserRole + 2) == 'time' if it_m else False
                    })
        self._mark_dirty()

    def _on_convert_uom_requested(self, row: int, current_uom: str, mnemonic: str):
        if not self._module_active(SystemModule.UOM_CONVERSION):
            self._warn_module_required(
                SystemModule.UOM_CONVERSION,
                "Configurar conversión dimensional",
            )
            return
        table = self._get_current_table()
        if not table:
            return

        it_uom = table.item(row, 3)
        current_conv = it_uom.data(Qt.UserRole + 4) if it_uom else None

        if current_conv and "base_uom" in current_conv:
            base_uom = current_conv["base_uom"]
            target_uom = current_conv.get("target_uom", current_uom)
        else:
            base_uom = current_uom
            target_uom = current_uom

        dlg = UomConversionDialog(
            base_uom=base_uom,
            current_uom=target_uom,
            mnemonic=mnemonic,
            parent=self
        )

        if dlg.exec():
            res = dlg.get_conversion_result()
            if res:
                table.apply_uom_conversion(row, res, get_history_cb=self.telemetry_buffer.get_history)
                self._mark_dirty()

    def _on_reset_uom_requested(self, row: int):
        table = self._get_current_table()
        if not table:
            return

        it_uom = table.item(row, 3)
        manual_conv = it_uom.data(Qt.UserRole + 4) if it_uom else None
        if not manual_conv:
            return

        original_base = manual_conv.get("base_uom", "unitless")
        if hasattr(table, 'apply_uom_conversion'):
            table.apply_uom_conversion(row, {"target_uom": original_base, "base_uom": original_base, "is_converted": False})
        else:
            it_uom.setText(original_base)
            it_uom.setData(Qt.UserRole + 4, None)

        table.viewport().update()
        self._mark_dirty()

    def _on_set_offset_requested(self, row: int, current_offset: float):
        """Solicita el valor del offset con el dato activo pre-cargado."""
        table = self._get_current_table()
        if not table:
            return

        it_mnem = table.item(row, 2)
        it_uom = table.item(row, 3)
        it_spark = table.item(row, 5)

        mnem = it_mnem.text().strip() if it_mnem else f"Fila {row + 1}"
        uom = it_uom.text().strip() if it_uom else ""

        # Leer offset persistido en la celda si vino como 0.0
        active_offset = current_offset
        if it_spark and abs(active_offset) < 1e-5:
            active_offset = float(it_spark.data(Qt.UserRole + 5) or 0.0)

        val, ok = QInputDialog.getDouble(
            self,
            "Calibración de Canal",
            f"Ingrese el valor de offset para <b>{mnem}</b> [{uom}]:",
            value=active_offset,
            minValue=-1000000.0,
            maxValue=1000000.0,
            decimals=3
        )

        if ok:
            table.apply_channel_offset(row, val)
            self._mark_dirty()
            
    def _on_clear_offset_requested(self, rows: list):
        """Remueve el offset de los canales seleccionados."""
        table = self._get_current_table()
        if not table:
            return

        for r in rows:
            if hasattr(table, 'apply_channel_offset'):
                table.apply_channel_offset(r, 0.0)
            else:
                it_offset = table.item(r, 4)
                if it_offset:
                    it_offset.setText("0.000")

        table.viewport().update()
        self._mark_dirty()

    def _on_delete_rows(self, rows: list):
        table = self._get_current_table()
        if not table or not rows:
            return

        master_indices_found = []
        for r in rows:
            it_mnem = table.item(r, 2)
            role = it_mnem.data(Qt.UserRole + 2) if it_mnem else "none"
            it_code = table.item(r, 0)
            code = it_code.text().strip() if it_code else f"Fila {r+1}"
            mnem = it_mnem.text().strip() if it_mnem else ""
            if role == "depth":
                master_indices_found.append(f"• Profundidad: {code} ({mnem})")
            elif role == "time":
                master_indices_found.append(f"• Tiempo: {code} ({mnem})")

        if master_indices_found:
            indices_str = "\n".join(master_indices_found)
            confirm = QMessageBox.warning(
                self,
                "Eliminación de Índice Maestro",
                f"La selección incluye curvas designadas como Índice Maestro WITSML:\n\n{indices_str}\n\n"
                "Si elimina estas curvas, la pestaña no podrá transmitir telemetría indexada "
                "hasta que asigne un nuevo índice maestro.\n\n¿Desea proceder?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No
            )
            if confirm != QMessageBox.Yes:
                return

        for r in reversed(sorted(rows)):
            table.removeRow(r)
        self._mark_dirty()

    def _add_empty_row(self):
        table = self._get_current_table()
        if not table or not self.active_connection_id:
            return

        existing_codes = set()
        for r in range(table.rowCount()):
            it = table.item(r, 0)
            if it:
                existing_codes.add(it.text().strip())

        next_code = "0108"
        for candidate in sorted(DEFAULT_WITS0_CATALOG.keys()):
            if candidate not in existing_codes:
                next_code = candidate
                break

        meta = resolve_wits_metadata(next_code)
        tab_name = self.tab_widget.tabText(self.tab_widget.currentIndex()).strip()

        row = table.rowCount()
        table.insertRow(row)

        m = ChannelMapping(
            id=None,
            connection_id=self.active_connection_id,
            tab_name=tab_name,
            raw_mnemonic=next_code,
            source_raw_mnemonic=None,
            witsml_channel=meta.witsml or f"CH_{next_code}",
            uom=meta.uom or "unitless",
            description=meta.desc or "",
            depth_index="Not Present",
            time_index="Not Present"
        )
        if hasattr(table, 'render_mapping_row'):
            table.render_mapping_row(row, m.__dict__)
        table.selectRow(row)
        table.setCurrentCell(row, 0)
        table.editItem(table.item(row, 0))
        self._mark_dirty()

    def _delete_selected_from_button(self):
        table = self._get_current_table()
        if not table:
            return
        selected = sorted(list(set(idx.row() for idx in table.selectedIndexes())))
        if not selected:
            return QMessageBox.information(self, "Eliminar", "Seleccione al menos una fila para eliminar.")
        self._on_delete_rows(selected)

    def _open_mapping_wizard(self):
        table = self._get_current_table()
        if not table or not self.active_connection_id:
            return QMessageBox.warning(self, "Aviso", "Seleccione una pestaña válida primero.")

        existing_codes = [
            table.item(r, 0).text().strip()
            for r in range(table.rowCount()) if table.item(r, 0)
        ]

        live_signals = self.telemetry_buffer.get_all_active_signals() if hasattr(self, 'telemetry_buffer') else []
        dlg = MappingWizardDialog(
            existing_codes,
            parent=self,
            live_signals=live_signals,
            license_service=self.license_service,
        )

        if dlg.exec():
            selected = dlg.get_selected_channels()
            if not selected:
                return

            tab_name = self.tab_widget.tabText(self.tab_widget.currentIndex()).strip()
            curr_rows = table.rowCount()
            table.setRowCount(curr_rows + len(selected))

            for i, ch in enumerate(selected):
                row = curr_rows + i
                m = ChannelMapping(
                    id=None,
                    connection_id=self.active_connection_id,
                    tab_name=tab_name,
                    raw_mnemonic=ch['code'],
                    source_raw_mnemonic=ch.get('source_raw_mnemonic'),
                    witsml_channel=ch['mnemonic'],
                    uom=ch['uom'],
                    description=ch.get('description', ''),
                    depth_index="Present" if ch.get('index_role') == "depth" else "Not Present",
                    time_index="Present" if ch.get('index_role') == "time" else "Not Present"
                )
                table.render_mapping_row(row, m.__dict__)

            self._mark_dirty()
            QMessageBox.information(self, "Asistente Completado", f"Se agregaron {len(selected)} canales a la pestaña '{tab_name}'.")

    def _apply_service_profile(self):
        table = self._get_current_table()
        if not table or not self.active_connection_id:
            return

        profiles = list_available_profiles()
        p_name, ok = QInputDialog.getItem(self, "Perfiles Operativos", "Seleccione plantilla:", profiles, 0, False)
        if ok and p_name:
            channels = get_service_profile_channels(p_name)
            tab_name = self.tab_widget.tabText(self.tab_widget.currentIndex()).strip()
            table.setRowCount(len(channels))

            for row, (code, mnem, uom, desc) in enumerate(channels):
                meta = self.mapping_service.resolve_channel_metadata(code) if self.mapping_service else {
                    'witsml': mnem, 'uom': uom, 'desc': desc, 'index': 'none'
                }
                m = ChannelMapping(
                    id=None,
                    connection_id=self.active_connection_id,
                    tab_name=tab_name,
                    raw_mnemonic=code,
                    source_raw_mnemonic=None,
                    witsml_channel=mnem or meta['witsml'],
                    uom=uom or meta['uom'],
                    description=desc or meta['desc'],
                    depth_index="Present" if meta['index'] == "depth" else "Not Present",
                    time_index="Present" if meta['index'] == "time" else "Not Present"
                )
                if hasattr(table, 'render_mapping_row'):
                    table.render_mapping_row(row, m.__dict__)
            self._mark_dirty()

    def _on_live_telemetry_received(self, conn_id: int, data_dict: dict):
        if not self.active_connection_id:
            self.active_connection_id = conn_id

        if str(conn_id) != str(self.active_connection_id):
            return

        updated_codes = set(self.telemetry_buffer.push_data(data_dict))
        table = self._get_current_table()
        if not table or not updated_codes:
            return

        for r in range(table.rowCount()):
            it_code = table.item(r, 0)
            it_src = table.item(r, 1)
            it_uom = table.item(r, 3)
            it_spark = table.item(r, 5)
            if not it_code or not it_spark:
                continue

            target_c = it_code.text().strip().replace(".", "").zfill(4)
            raw_src = it_src.text().strip() if it_src else ""
            src_c = raw_src.replace(".", "").zfill(4) if (raw_src and raw_src != "-") else ""
            eff_code = src_c if src_c else target_c

            if eff_code in updated_codes:
                raw_history = self.telemetry_buffer.get_history(eff_code)
                conv_data = it_uom.data(Qt.UserRole + 4) if it_uom else None
                offset_val = float(it_spark.data(Qt.UserRole + 5) or 0.0)

                if hasattr(table, '_get_transformed_history'):
                    history = table._get_transformed_history(
                        eff_code, conv_data, self.telemetry_buffer.get_history, offset=offset_val
                    )
                else:
                    history = raw_history

                target_uom = conv_data.get("target_uom") if (conv_data and conv_data.get("is_converted")) else (it_uom.text().strip() if it_uom else "")

                it_spark.setData(Qt.UserRole, history)
                it_spark.setData(Qt.UserRole + 3, target_uom)

        table.viewport().update()
        self._update_status_banner()

    def _export_file(self):
        table = self._get_current_table()
        if not table:
            return
        tab_name = self.tab_widget.tabText(self.tab_widget.currentIndex()).strip()
        path, _ = QFileDialog.getSaveFileName(self, "Exportar Mapeos", f"{tab_name}_mappings.json", "JSON (*.json);;CSV (*.csv)")
        if path:
            raw_channels = []
            for r in range(table.rowCount()):
                it_mnem = table.item(r, 2)
                role = it_mnem.data(Qt.UserRole + 2) if it_mnem else "none"
                raw_channels.append({
                    'channel': table.item(r, 0).text().strip() if table.item(r, 0) else "",
                    'source_channel': table.item(r, 1).text().strip() if table.item(r, 1) else "",
                    'mnemonic': it_mnem.text().strip() if it_mnem else "",
                    'uom': table.item(r, 3).text().strip() if table.item(r, 3) else "",
                    'description': table.item(r, 4).text().strip() if table.item(r, 4) else "",
                    'index_role': role
                })
            if self.file_storage.export_mappings(path, tab_name, raw_channels):
                QMessageBox.information(self, "Exportación", f"Archivo generado en: {path}")

    def _import_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Importar Mapeos", "", "Archivos de Mapeo (*.json *.csv)")
        if path:
            ok, msg, data = self.file_storage.import_mappings(path)
            if not ok:
                return QMessageBox.critical(self, "Error al Importar", msg)

            tab_name = data.get('tab_name', 'General')
            imported_channels = data.get('channels', [])
            table = self._get_current_table()
            if not table:
                return

            table.setRowCount(len(imported_channels))
            for row, c in enumerate(imported_channels):
                idx_role = c.get('index_role', 'none')
                m = ChannelMapping(
                    id=None,
                    connection_id=self.active_connection_id,
                    tab_name=tab_name,
                    raw_mnemonic=c.get('channel', ''),
                    source_raw_mnemonic=c.get('source_channel'),
                    witsml_channel=c.get('mnemonic', ''),
                    uom=c.get('uom', 'unitless'),
                    description=c.get('description', ''),
                    depth_index="Present" if idx_role == "depth" else "Not Present",
                    time_index="Present" if idx_role == "time" else "Not Present"
                )
                if hasattr(table, 'render_mapping_row'):
                    table.render_mapping_row(row, m.__dict__)

            self._mark_dirty()
            QMessageBox.information(self, "Importación", msg)

    def show_context_help(self) -> None:
        dialog = ContextHelpDialog(
            title="Ayuda: Mapeo de Canales",
            subtitle="Asociación de códigos WITS0 con mnemónicos y unidades WITSML.",
            sections=self._help_sections(),
            parent=self,
        )
        dialog.exec()

    def _help_sections(self) -> list[HelpSection]:
        return [
            HelpSection(
                "Conexión y pestañas operativas",
                "La barra superior selecciona la conexión WITS0 activa. Cada "
                "pestaña representa un conjunto de mapeos independiente y puede "
                "crearse, renombrarse o cerrarse.",
                (
                    "Use 'Ctrl+F' para enfocar el filtro de canales.",
                    "La pestaña '+' crea un conjunto nuevo sin afectar los existentes.",
                    "El indicador de cambios pendientes recuerda guardar antes de cambiar.",
                ),
            ),
            HelpSection(
                "Tabla de canales",
                "Cada fila relaciona el código de origen WITS0 con el mnemónico "
                "WITSML, la unidad, la descripción y el rol de índice. Las columnas "
                "de historial y sparkline muestran telemetría en vivo.",
                (
                    "El filtro segmentado alterna entre todos, en vivo y ruteados.",
                    "El menú contextual permite asignar índice, ruteo, offset y conversión de unidades.",
                    "Solo debe existir un índice de profundidad o uno de tiempo por log.",
                ),
            ),
            HelpSection(
                "Plantillas y archivos",
                "La barra inferior permite aplicar plantillas operativas, importar "
                "mapeos desde JSON/CSV y exportar la pestaña activa.",
                (
                    "Revise los mnemónicos y unidades después de importar.",
                    "Guarde los cambios para persistirlos en la base de datos.",
                ),
            ),
            HelpSection(
                "Licencia y módulos",
                "Las funciones de mapeo avanzado, ruteo y perfiles pueden requerir "
                "módulos específicos de la licencia.",
                (
                    "El módulo 'core' siempre está disponible.",
                    "Consulte 'Sistema' para ver el estado de los módulos.",
                ),
            ),
        ]

    def _apply_theme(self, tokens: ThemeTokens):
        """Aplica estilos conforme al sistema de diseño Industrial Slate."""
        self._tokens = tokens

        self.btn_add_tab_corner.setIcon(IconProvider.get_icon(AppIcon.ACTION_ADD, color=tokens.accent_primary))
        self.btn_add_tab_corner.setStyleSheet(f"""
            QPushButton {{
                background-color: {tokens.bg_surface};
                border: 1px solid {tokens.border_default};
                border-radius: 4px;
                padding: 2px;
            }}
            QPushButton:hover {{
                background-color: {tokens.bg_elevated};
                border-color: {tokens.border_focus};
            }}
        """)

        # Actualizar icono de carpeta en pestañas activas
        folder_icon = IconProvider.get_icon(AppIcon.FOLDER_OPEN, color=tokens.border_focus)
        for i in range(self.tab_widget.count()):
            self.tab_widget.setTabIcon(i, folder_icon)