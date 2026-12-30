"""
features/channel_mapping/presentation/menus/channel_context_menu.py
Gestor del menú contextual para la tabla de canales de telemetría.
Aplica reglas dinámicas de estado, detección correcta de offset activo en columna 5
y delega la apertura de diálogos al panel sin duplicidades.
"""
from typing import List, Optional, Any
from PySide6.QtWidgets import QMenu, QWidget
from PySide6.QtCore import Signal, Qt, QPoint, QPointF

from ui.styles.icons import AppIcon
from ui.styles.icon_provider import IconProvider
from ui.styles.theme_manager import ThemeManager
from ui.styles.tokens import ThemeTokens


class ChannelContextMenu(QMenu):
    """Menú contextual flotante para configuración de canales y roles maestros."""

    set_index_role_requested = Signal(object, str)
    open_routing_requested = Signal(int)
    routing_requested = open_routing_requested
    delete_rows_requested = Signal(list)
    delete_requested = delete_rows_requested

    set_offset_requested = Signal(int, float)
    open_offset_requested = Signal(int, float)
    clear_offset_requested = Signal(object)

    depth_index_requested = Signal(int)
    time_index_requested = Signal(int)
    clear_index_requested = Signal(list)
    clear_routing_requested = Signal(list)
    convert_uom_requested = Signal(int, str, str)
    reset_uom_requested = Signal(int)

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.theme_manager = ThemeManager()
        self._tokens: ThemeTokens = self.theme_manager.tokens

    def exec_menu(self, *args, **kwargs):
        pos: Optional[QPoint] = None
        selected_rows: List[int] = []
        table_view: Optional[Any] = None

        for arg in args:
            if isinstance(arg, (QPoint, QPointF)):
                pos = arg.toPoint() if isinstance(arg, QPointF) else arg
            elif isinstance(arg, (list, tuple, set)):
                selected_rows = [int(r) for r in arg]
            elif isinstance(arg, QWidget):
                table_view = arg

        if table_view and not selected_rows:
            if hasattr(table_view, 'selectionModel') and table_view.selectionModel():
                selected_rows = sorted(list(set(idx.row() for idx in table_view.selectionModel().selectedRows())))
            elif hasattr(table_view, 'selectedItems'):
                selected_rows = sorted(list(set(it.row() for it in table_view.selectedItems())))

        if not selected_rows:
            return

        self.clear()
        tokens = self.theme_manager.tokens
        single_row = (len(selected_rows) == 1)
        r0 = selected_rows[0]

        curr_uom = "unitless"
        mnem = ""
        current_offset = 0.0
        has_custom_offset = False
        has_routing = False
        current_role = "none"

        if table_view is not None:
            it_mnem = table_view.item(r0, 2)
            it_uom = table_view.item(r0, 3)
            mnem = it_mnem.text().strip() if it_mnem else ""
            curr_uom = it_uom.text().replace(" ⚡", "").strip() if it_uom else "unitless"

            # Inspección correcta del Offset en Columna 5 (En Vivo / Tendencia)
            it_spark = table_view.item(r0, 5)
            if it_spark:
                try:
                    current_offset = float(it_spark.data(Qt.UserRole + 5) or 0.0)
                    has_custom_offset = abs(current_offset) > 1e-5
                except (ValueError, TypeError):
                    current_offset = 0.0
                    has_custom_offset = False

            if it_mnem:
                current_role = it_mnem.data(Qt.UserRole + 2) or "none"
                has_routing = bool(it_mnem.data(Qt.UserRole + 1))

        # ---------------------------------------------------------------------
        # 1. Asignación de Índices Maestros (Fila individual)
        # ---------------------------------------------------------------------
        if single_row:
            if current_role != "depth":
                act_depth = self.addAction(
                    IconProvider.get_icon(AppIcon.INDEX_DEPTH, color=tokens.semantic_success),
                    "Establecer como Índice de Profundidad (DEPTH)"
                )
                act_depth.triggered.connect(lambda: self._on_depth_selected(selected_rows))

            if current_role != "time":
                act_time = self.addAction(
                    IconProvider.get_icon(AppIcon.INDEX_TIME, color=tokens.semantic_info),
                    "Establecer como Índice de Tiempo (DATE_TIME)"
                )
                act_time.triggered.connect(lambda: self._on_time_selected(selected_rows))

            self.addSeparator()

            # -----------------------------------------------------------------
            # 2. Conversión de Unidades UOM y Calibración de Offset
            # -----------------------------------------------------------------
            act_convert_uom = self.addAction(
                IconProvider.get_icon(AppIcon.SETTINGS, color=tokens.border_focus),
                "Convertir Unidad (UOM)..."
            )
            act_convert_uom.triggered.connect(lambda: self.convert_uom_requested.emit(r0, curr_uom, mnem))

            it_uom_check = table_view.item(r0, 3) if table_view else None
            if it_uom_check and it_uom_check.data(Qt.UserRole + 4) is not None:
                act_reset_uom = self.addAction(
                    IconProvider.get_icon(AppIcon.ACTION_REFRESH, color=tokens.text_secondary),
                    "Restablecer Unidad Nativa"
                )
                act_reset_uom.triggered.connect(lambda: self.reset_uom_requested.emit(r0))

            offset_label = f"Ajustar Offset de Calibración ({current_offset:+.3f})..." if has_custom_offset else "Ajustar Offset de Calibración..."
            act_offset = self.addAction(
                IconProvider.get_icon(AppIcon.SETTINGS, color=tokens.text_secondary),
                offset_label
            )
            act_offset.triggered.connect(lambda: self.set_offset_requested.emit(r0, current_offset))

            if has_custom_offset:
                act_clear_offset = self.addAction(
                    IconProvider.get_icon(AppIcon.ACTION_REFRESH, color=tokens.semantic_warning),
                    f"Restablecer Offset ({current_offset:+.3f} → 0.0)"
                )
                act_clear_offset.triggered.connect(lambda: self.clear_offset_requested.emit(selected_rows))

            self.addSeparator()

            # -----------------------------------------------------------------
            # 3. Re-enrutamiento Físico
            # -----------------------------------------------------------------
            act_route = self.addAction(
                IconProvider.get_icon(AppIcon.REROUTED_CHANNEL, color=tokens.semantic_warning),
                "Re-enrutar Canal Físico..."
            )
            act_route.triggered.connect(lambda: self.open_routing_requested.emit(r0))

        # ---------------------------------------------------------------------
        # 4. Operaciones Colectivas
        # ---------------------------------------------------------------------
        if has_routing or not single_row:
            act_clear_route = self.addAction(
                IconProvider.get_icon(AppIcon.ACTION_REFRESH, color=tokens.text_secondary),
                "Quitar Re-enrutamiento"
            )
            act_clear_route.triggered.connect(lambda: self.clear_routing_requested.emit(selected_rows))

        if current_role != "none" or not single_row:
            act_clear_idx = self.addAction(
                IconProvider.get_icon(AppIcon.STATE_ERROR, color=tokens.text_secondary),
                "Quitar Rol Maestro (Prof/Tiempo)"
            )
            act_clear_idx.triggered.connect(lambda: self._on_clear_index_selected(selected_rows))

        if not single_row:
            act_clear_offset_bulk = self.addAction(
                IconProvider.get_icon(AppIcon.ACTION_REFRESH, color=tokens.text_secondary),
                "Restablecer Offsets (0.0)"
            )
            act_clear_offset_bulk.triggered.connect(lambda: self.clear_offset_requested.emit(selected_rows))

        self.addSeparator()

        # ---------------------------------------------------------------------
        # 5. Eliminación de Filas
        # ---------------------------------------------------------------------
        del_label = "Eliminar Canal" if single_row else f"Eliminar {len(selected_rows)} Canales"
        act_del = self.addAction(
            IconProvider.get_icon(AppIcon.ACTION_DELETE, color=tokens.semantic_error),
            del_label
        )
        act_del.triggered.connect(lambda: self.delete_rows_requested.emit(selected_rows))

        if pos is not None:
            self.exec(pos)

    def show_context_menu(self, *args, **kwargs):
        self.exec_menu(*args, **kwargs)

    def _on_depth_selected(self, rows: List[int]):
        self.set_index_role_requested.emit(rows, "depth")
        if rows:
            self.depth_index_requested.emit(rows[0])

    def _on_time_selected(self, rows: List[int]):
        self.set_index_role_requested.emit(rows, "time")
        if rows:
            self.time_index_requested.emit(rows[0])

    def _on_clear_index_selected(self, rows: List[int]):
        self.set_index_role_requested.emit(rows, "none")
        self.clear_index_requested.emit(rows)


class ChannelContextMenuHandler(ChannelContextMenu):
    pass