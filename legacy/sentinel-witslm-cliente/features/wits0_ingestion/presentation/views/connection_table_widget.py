"""
features/wits0_ingestion/presentation/views/connection_table_widget.py
Tabla de conexiones WITS0 bajo Industrial Slate y QtAwesome.
Soporta doble clic para arranque directo, estados intermedios (conectando, reintentando)
e iconografía institucional mediante IconProvider y AppIcon.
"""
from typing import List, Dict, Any, Optional, Callable
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QTableWidget, QTableWidgetItem,
    QHeaderView, QPushButton, QLabel, QMenu, QApplication
)
from PySide6.QtCore import Signal, Qt, QPoint
from PySide6.QtGui import QColor, QBrush, QFont

from ui.styles.density import DensityManager, DensityMetrics
from ui.styles.icons import AppIcon
from ui.styles.icon_provider import IconProvider
from ui.styles.theme_manager import ThemeManager
from ui.styles.tokens import ThemeTokens


class ConnectionTableWidget(QWidget):
    """Tabla de enlaces configurados con acción rápida de conexión/desconexión y doble clic."""

    connection_selected = Signal(int, dict)
    toggle_requested = Signal(int)
    quick_toggle_requested = toggle_requested  # Alias de compatibilidad
    mapping_requested = Signal(int)
    delete_requested = Signal(int)

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.theme_manager = ThemeManager()
        self._density_manager = DensityManager()
        self._tokens: ThemeTokens = self.theme_manager.tokens
        self._density: DensityMetrics = self._density_manager.metrics
        self._connections: List[Dict[str, Any]] = []
        self._is_running_checker: Optional[Callable[[int], bool]] = None

        self._setup_ui()
        self._apply_theme(self._tokens)
        self.theme_manager.theme_changed.connect(self._apply_theme)
        self._density_manager.density_changed.connect(self.apply_density)

    def _setup_ui(self):
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(6)

        # 4 columnas limpias: Nombre, Protocolo, Punto de Enlace, Acción
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels([
            "Nombre de Enlace", "Protocolo", "Punto de Enlace / Configuración", "Acción"
        ])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.verticalHeader().setDefaultSectionSize(self._density.table_row_height)

        # Eventos de Selección, Doble Clic y Menú Contextual
        self.table.itemSelectionChanged.connect(self._on_row_selected)
        self.table.cellDoubleClicked.connect(self._on_cell_double_clicked)
        self.table.customContextMenuRequested.connect(self._show_context_menu)

        self._layout.addWidget(self.table)

    def apply_density(self, metrics: DensityMetrics) -> None:
        self._density = metrics
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(metrics.card_spacing)
        self.table.verticalHeader().setDefaultSectionSize(metrics.table_row_height)
        self._apply_theme(self._tokens)

    def populate(self, connections: List[Dict[str, Any]], is_running_func: Optional[Callable[[int], bool]] = None):
        """Puebla las filas asociando el ID de conexión internamente en Qt.UserRole."""
        self._connections = connections
        self._is_running_checker = is_running_func
        current_selected_id = self.get_selected_id()

        self.table.blockSignals(True)
        self.table.setRowCount(len(connections))

        row_to_reselect = -1

        for row, conn in enumerate(connections):
            cid = int(conn.get("id", row + 1))
            name = str(conn.get("name", f"Enlace #{cid}"))
            ctype = str(conn.get("type", conn.get("protocol", "TCP Client"))).upper()
            host = conn.get("host", "127.0.0.1")
            port = conn.get("port", "5000")
            baud = conn.get("baudrate", "")

            if "SERIAL" in ctype or "RS" in ctype:
                serial_endpoint = conn.get("serial_port") or port
                endpoint = f"{serial_endpoint} @ {baud} bps" if baud else str(serial_endpoint)
            else:
                endpoint = f"{host}:{port}"

            # 1. Nombre de Enlace
            it_name = QTableWidgetItem(name)
            it_name.setData(Qt.UserRole, cid)
            it_name.setTextAlignment(Qt.AlignVCenter | Qt.AlignLeft)
            font_name = it_name.font()
            font_name.setBold(True)
            it_name.setFont(font_name)
            self.table.setItem(row, 0, it_name)

            # 2. Protocolo (Formateado y con color semántico)
            it_proto = QTableWidgetItem(self._format_protocol_label(ctype))
            it_proto.setTextAlignment(Qt.AlignCenter)
            it_proto.setForeground(QBrush(self._get_protocol_color(ctype)))
            self.table.setItem(row, 1, it_proto)

            # 3. Punto de Enlace (Monoespaciado técnico)
            it_end = QTableWidgetItem(endpoint)
            it_end.setTextAlignment(Qt.AlignCenter)
            it_end.setFont(QFont("Consolas, Courier New, monospace", self._density.font_size_small))
            endpoint_color = (
                self._tokens.semantic_warning
                if "SERIAL" in ctype
                else self._tokens.semantic_success
            )
            it_end.setForeground(QBrush(QColor(endpoint_color)))
            self.table.setItem(row, 2, it_end)

            # 4. Acción (Botón interactivo con icono vectorial)
            is_active = is_running_func(cid) if is_running_func else False
            btn_act = QPushButton()
            btn_act.setFixedSize(
                28 if self._density.is_compact else 32,
                20 if self._density.is_compact else 24,
            )
            self._apply_button_state(btn_act, "STREAMING" if is_active else "STOPPED")
            btn_act.clicked.connect(lambda *_, target_id=cid: self.toggle_requested.emit(target_id))

            w_container = QWidget()
            l_act = QHBoxLayout(w_container)
            l_act.setContentsMargins(4, 2, 4, 2)
            l_act.setAlignment(Qt.AlignCenter)
            l_act.addWidget(btn_act)
            self.table.setCellWidget(row, 3, w_container)

            if current_selected_id is not None and cid == current_selected_id:
                row_to_reselect = row

        self.table.blockSignals(False)

        if row_to_reselect >= 0:
            self.table.selectRow(row_to_reselect)
        elif self.table.rowCount() > 0 and current_selected_id is None:
            self.table.selectRow(0)

    def update_connection_running_state(self, conn_id: int, is_active: bool):
        """Actualiza el botón de acción según si la conexión está corriendo o detenida."""
        state_key = "STREAMING" if is_active else "STOPPED"
        self.update_connection_status(conn_id, state_key)

    def update_connection_status(self, conn_id: int, status_txt: str = "", color_hex: str = ""):
        """Actualiza el botón de acción reconociendo estados intermedios y aplicando iconos semánticos."""
        state_key = self._normalize_status_key(status_txt)
        for r in range(self.table.rowCount()):
            it = self.table.item(r, 0)
            if it and it.data(Qt.UserRole) == conn_id:
                w_act = self.table.cellWidget(r, 3)
                if w_act:
                    btn = w_act.findChild(QPushButton)
                    if btn:
                        self._apply_button_state(btn, state_key)
                break

    def get_selected_id(self) -> Optional[int]:
        """Retorna el ID de la conexión seleccionada almacenado en Qt.UserRole."""
        selected_rows = self.table.selectionModel().selectedRows()
        if not selected_rows:
            return None
        row = selected_rows[0].row()
        it_name = self.table.item(row, 0)
        if it_name:
            val = it_name.data(Qt.UserRole)
            if val is not None:
                try:
                    return int(val)
                except (ValueError, TypeError):
                    return None
        return None

    def clearSelection(self):
        """Limpia la selección activa en la tabla."""
        self.table.clearSelection()

    # -------------------------------------------------------------------------
    # Renderizado y Estilizado de Botones según Estado
    # -------------------------------------------------------------------------
    def _apply_button_state(self, btn: QPushButton, state_key: str):
        tokens = self._tokens
        btn.setProperty("connection_state", state_key)

        if state_key == "STREAMING":
            btn.setEnabled(True)
            btn.setIcon(IconProvider.get_icon(AppIcon.TRANSMIT_STOP, color=tokens.text_on_accent))
            btn.setToolTip("Detener recepción WITS0 activa")
            btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: {tokens.semantic_error};
                    border: none;
                    border-radius: 4px;
                    padding: 2px;
                }}
                QPushButton:hover {{
                    background-color: {tokens.semantic_error};
                    border: 1px solid {tokens.border_focus};
                }}
            """)
        elif state_key in ("CONNECTING", "RETRYING"):
            btn.setEnabled(False)
            btn.setIcon(IconProvider.get_icon(AppIcon.ACTION_REFRESH, color=tokens.text_on_accent))
            msg = "Intentando establecer enlace..." if state_key == "CONNECTING" else "Reintentando conexión perdida..."
            btn.setToolTip(msg)
            btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: {tokens.semantic_warning};
                    border: none;
                    border-radius: 4px;
                    padding: 2px;
                }}
            """)
        else:  # STOPPED o ERROR
            btn.setEnabled(True)
            btn.setIcon(IconProvider.get_icon(AppIcon.TRANSMIT_START, color=tokens.text_on_accent))
            btn.setToolTip("Iniciar recepción WITS0")
            btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: {tokens.semantic_success};
                    border: none;
                    border-radius: 4px;
                    padding: 2px;
                }}
                QPushButton:hover {{
                    background-color: {tokens.semantic_success};
                    border: 1px solid {tokens.border_focus};
                }}
            """)

    def _normalize_status_key(self, raw_status: str) -> str:
        s = raw_status.upper()
        # El orden importa: "DESCONECTADO" contiene "CONECTADO" y
        # "Error de conexión" contiene "CONECT". Se evalúan primero los
        # estados negativos y de reintento.
        if any(tag in s for tag in ("DESCONECT", "DETENID", "STOPPED")):
            return "STOPPED"
        if any(tag in s for tag in ("RETRY", "RECONECT", "REINTENT", "⟳")):
            return "RETRYING"
        if any(tag in s for tag in ("ERR", "FALLO", "TIMEOUT", "🔴")):
            return "ERROR"
        if any(tag in s for tag in ("STREAM", "🟢", "LÍNEA", "ACTIVO", "CONECTADO", "ESCUCHANDO")):
            return "STREAMING"
        if any(tag in s for tag in ("CONECT", "INICIANDO", "ABRIENDO", "ENLACE", "◌")):
            return "CONNECTING"
        return "STOPPED"

    def _format_protocol_label(self, ctype: str) -> str:
        if "CLIENT" in ctype:
            return "TCP Client"
        elif "SERVER" in ctype:
            return "TCP Server"
        elif "UDP" in ctype:
            return "UDP Direct"
        elif "SERIAL" in ctype or "RS" in ctype:
            return "Serial RS-232"
        return ctype

    def _get_protocol_color(self, ctype: str) -> QColor:
        tokens = self._tokens
        if "CLIENT" in ctype:
            return QColor(tokens.accent_primary)
        elif "SERVER" in ctype:
            return QColor(tokens.semantic_pending)
        elif "UDP" in ctype:
            return QColor(tokens.semantic_warning)
        elif "SERIAL" in ctype or "RS" in ctype:
            return QColor(tokens.semantic_success)
        return QColor(tokens.text_secondary)

    # -------------------------------------------------------------------------
    # Manejadores de Eventos
    # -------------------------------------------------------------------------
    def _on_row_selected(self):
        cid = self.get_selected_id()
        if cid is not None:
            conn_data = next((c for c in self._connections if int(c.get("id", -1)) == cid), {})
            self.connection_selected.emit(cid, conn_data)

    def _on_cell_double_clicked(self, row: int, col: int):
        """Doble clic en cualquier celda conmuta inmediatamente el enlace."""
        it_name = self.table.item(row, 0)
        if it_name:
            cid = it_name.data(Qt.UserRole)
            if cid is not None:
                self.toggle_requested.emit(int(cid))

    def _show_context_menu(self, pos: QPoint):
        item = self.table.itemAt(pos)
        if not item:
            return

        row = item.row()
        it_name = self.table.item(row, 0)
        it_end = self.table.item(row, 2)
        if not it_name:
            return

        cid = it_name.data(Qt.UserRole)
        if cid is None:
            return

        is_active = self._is_running_checker(cid) if self._is_running_checker else False
        tokens = self._tokens

        menu = QMenu(self)
        menu.setStyleSheet(f"""
            QMenu {{
                background-color: {tokens.bg_surface};
                border: 1px solid {tokens.border_default};
                color: {tokens.text_primary};
                padding: 4px;
            }}
            QMenu::item {{
                padding: 5px 20px 5px 20px;
                border-radius: 4px;
            }}
            QMenu::item:selected {{
                background-color: {tokens.accent_primary};
                color: #FFFFFF;
            }}
            QMenu::separator {{
                height: 1px;
                background: {tokens.border_subtle};
                margin: 4px 8px;
            }}
        """)

        # 1. Iniciar / Detener
        if is_active:
            act_toggle = menu.addAction(
                IconProvider.get_icon(AppIcon.TRANSMIT_STOP, color=tokens.semantic_error),
                "Detener Recepción"
            )
        else:
            act_toggle = menu.addAction(
                IconProvider.get_icon(AppIcon.TRANSMIT_START, color=tokens.semantic_success),
                "Iniciar Recepción"
            )
        act_toggle.triggered.connect(lambda: self.toggle_requested.emit(cid))

        # 2. Configurar Mapeo
        act_map = menu.addAction(
            IconProvider.get_icon(AppIcon.NAV_MAPPINGS, color=tokens.accent_primary),
            "Configurar Mapeo de Canales"
        )
        act_map.triggered.connect(lambda: self.mapping_requested.emit(cid))

        menu.addSeparator()

        # 3. Copiar Endpoint
        if it_end:
            act_copy = menu.addAction(
                IconProvider.get_icon(AppIcon.ACTION_DUPLICATE, color=tokens.text_secondary),
                "Copiar Endpoint al Portapapeles"
            )
            act_copy.triggered.connect(lambda: QApplication.clipboard().setText(it_end.text()))

        menu.addSeparator()

        # 4. Eliminar
        act_del = menu.addAction(
            IconProvider.get_icon(AppIcon.ACTION_DELETE, color=tokens.semantic_error),
            "Eliminar Conexión"
        )
        act_del.triggered.connect(lambda: self.delete_requested.emit(cid))

        menu.exec(self.table.viewport().mapToGlobal(pos))

    def _apply_theme(self, tokens: ThemeTokens):
        self._tokens = tokens
        self.table.setStyleSheet(f"""
            QTableWidget {{
                background-color: {tokens.bg_surface};
                color: {tokens.text_primary};
                border: 1px solid {tokens.border_default};
                gridline-color: {tokens.border_subtle};
            }}
            QHeaderView::section {{
                background-color: {tokens.bg_elevated};
                color: {tokens.text_secondary};
                font-weight: bold;
                font-size: {self._density.font_size_small}px;
                border: 1px solid {tokens.border_default};
                padding: {self._density.header_padding_v}px {self._density.header_padding_h}px;
            }}
        """)
        self._refresh_item_colors()

    def _refresh_item_colors(self) -> None:
        """Reaplica colores, tipografía e iconos sin reconstruir la tabla."""
        for row in range(self.table.rowCount()):
            it_proto = self.table.item(row, 1)
            if it_proto is None:
                continue
            ctype = it_proto.text().upper()
            it_proto.setForeground(QBrush(self._get_protocol_color(ctype)))

            it_end = self.table.item(row, 2)
            if it_end is not None:
                it_end.setFont(
                    QFont(
                        "Consolas, Courier New, monospace",
                        self._density.font_size_small,
                    )
                )
                endpoint_color = (
                    self._tokens.semantic_warning
                    if "SERIAL" in ctype
                    else self._tokens.semantic_success
                )
                it_end.setForeground(QBrush(QColor(endpoint_color)))

            w_act = self.table.cellWidget(row, 3)
            if w_act is None:
                continue
            btn = w_act.findChild(QPushButton)
            if btn is None:
                continue
            state_key = btn.property("connection_state")
            if not state_key:
                it_name = self.table.item(row, 0)
                cid = it_name.data(Qt.UserRole) if it_name is not None else None
                is_active = (
                    self._is_running_checker(int(cid))
                    if self._is_running_checker is not None and cid is not None
                    else False
                )
                state_key = "STREAMING" if is_active else "STOPPED"
            self._apply_button_state(btn, str(state_key))