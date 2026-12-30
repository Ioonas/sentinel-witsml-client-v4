"""
features/channel_mapping/presentation/views/mapping_top_bar_widget.py
Barra superior de selección de conexión activa y filtrado reactivo.
Utiliza el componente compartido SegmentedPillFilter, IconProvider e Industrial Slate.
"""
from typing import List, Dict, Any, Optional
from PySide6.QtWidgets import QWidget, QHBoxLayout, QLabel, QComboBox, QLineEdit
from PySide6.QtCore import Signal, Qt

from ui.styles.density import DensityManager, DensityMetrics
from ui.styles.icons import AppIcon
from ui.styles.icon_provider import IconProvider
from ui.styles.theme_manager import ThemeManager
from ui.styles.tokens import ThemeTokens
from shared.presentation.widgets.context_help_button import ContextHelpButton
from shared.presentation.widgets.segmented_filter import SegmentedPillFilter


class MappingTopBarWidget(QWidget):
    """Barra superior que coordina la conexión activa y los criterios de filtrado."""

    connection_changed = Signal(int)
    filter_changed = Signal(str, int)  # (search_text, filter_mode: 0=Todos, 1=En Vivo, 2=Ruteados)

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.theme_manager = ThemeManager()
        self._density_manager = DensityManager()
        self._tokens: ThemeTokens = self.theme_manager.tokens
        self._density: DensityMetrics = self._density_manager.metrics
        self._current_filter_mode = 0

        self._setup_ui()
        self._apply_theme(self._tokens)
        self.theme_manager.theme_changed.connect(self._apply_theme)
        self._density_manager.density_changed.connect(self.apply_density)

    def _setup_ui(self):
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(0, 4, 0, 4)
        self._layout.setSpacing(10)

        # 1. Selector de Conexión
        self.lbl_conn = QLabel("Conexión WITS0:")
        self.lbl_conn.setStyleSheet("font-weight: bold;")
        self._layout.addWidget(self.lbl_conn)

        self.cbo_connections = QComboBox()
        self.cbo_connections.setMinimumWidth(220)
        self.cbo_connections.currentIndexChanged.connect(self._on_combo_changed)
        self._layout.addWidget(self.cbo_connections)

        self._layout.addSpacing(10)

        # 2. Campo de Búsqueda
        self.txt_search = QLineEdit()
        self.txt_search.setPlaceholderText("Buscar por código o mnemónico... (Ctrl+F)")
        self.txt_search.setClearButtonEnabled(True)
        self.txt_search.textChanged.connect(self._emit_filter)
        self._layout.addWidget(self.txt_search, 1)

        # Alias de compatibilidad retroactiva
        self.txt_filter = self.txt_search

        # 3. Filtro Segmentado Compartido (Pill Filter)
        filter_options = [
            ("Todos", "all"),
            ("En Vivo", "live"),
            ("Ruteados", "routed")
        ]
        self.pill_filter = SegmentedPillFilter(filter_options, default_index=0, parent=self)
        self.pill_filter.filter_changed.connect(self._on_pill_changed)
        self._layout.addWidget(self.pill_filter)

        self.btn_help = ContextHelpButton("Mostrar ayuda del mapeo de canales")
        self._layout.addWidget(self.btn_help)

        self.filter_group = getattr(self.pill_filter, "_btn_group", None)

    def apply_density(self, metrics: DensityMetrics) -> None:
        self._density = metrics
        self._layout.setContentsMargins(0, 2, 0, 2)
        self._layout.setSpacing(metrics.layout_spacing)
        self.cbo_connections.setMinimumWidth(180 if metrics.is_compact else 220)
        apply_density = getattr(self.pill_filter, "apply_density", None)
        if callable(apply_density):
            apply_density(metrics)
        self._apply_theme(self._tokens)

    def get_current_connection_id(self) -> Optional[int]:
        data = self.cbo_connections.currentData()
        if data is not None:
            try:
                return int(data)
            except (ValueError, TypeError):
                return None
        return None

    def set_current_connection_id(self, conn_id: int) -> bool:
        for i in range(self.cbo_connections.count()):
            if self.cbo_connections.itemData(i) == conn_id:
                self.cbo_connections.setCurrentIndex(i)
                return True
        return False

    def set_current_connection(self, conn_id: int):
        self.set_current_connection_id(conn_id)

    def get_search_text(self) -> str:
        return self.txt_search.text().strip().lower()

    def get_filter_mode(self) -> int:
        return self._current_filter_mode

    def set_focus_to_filter(self):
        self.txt_search.setFocus()
        self.txt_search.selectAll()

    def _on_combo_changed(self, idx: int):
        conn_id = self.cbo_connections.currentData()
        if conn_id is not None:
            try:
                self.connection_changed.emit(int(conn_id))
            except (ValueError, TypeError):
                pass

    def _on_pill_changed(self, idx: int, key: str):
        self._current_filter_mode = idx
        self._emit_filter()

    def _emit_filter(self):
        query = self.txt_search.text().strip().lower()
        self.filter_changed.emit(query, self._current_filter_mode)

    def populate_connections(self, connections: List[Dict[str, Any]], active_id: Optional[int] = None):
        self.cbo_connections.blockSignals(True)
        self.cbo_connections.clear()
        selected_idx = 0

        for i, c in enumerate(connections):
            cid = c.get("id") if isinstance(c, dict) else getattr(c, "id", None)
            name = c.get("name") if isinstance(c, dict) else getattr(c, "name", f"Conexión #{cid}")
            self.cbo_connections.addItem(str(name), cid)
            if active_id is not None and cid == active_id:
                selected_idx = i

        if self.cbo_connections.count() > 0:
            self.cbo_connections.setCurrentIndex(selected_idx)
        self.cbo_connections.blockSignals(False)

    def update_pill_counts(self, total: int, live: int, routed: int):
        self.pill_filter.update_label(0, f"Todos ({total})")
        self.pill_filter.update_label(1, f"En Vivo ({live})")
        self.pill_filter.update_label(2, f"Ruteados ({routed})")

    def _apply_theme(self, tokens: ThemeTokens):
        self._tokens = tokens
        padding = f"{self._density.input_padding_v}px {self._density.input_padding_h}px"
        self.lbl_conn.setStyleSheet(
            f"color: {tokens.text_primary}; font-size: {self._density.font_size}px; "
            f"font-weight: bold; background-color: transparent;"
        )
        self.cbo_connections.setStyleSheet(f"""
            QComboBox {{
                background-color: {tokens.bg_canvas};
                color: {tokens.text_primary};
                border: 1px solid {tokens.border_default};
                border-radius: 4px;
                padding: {padding};
            }}
            QComboBox:focus {{
                border-color: {tokens.border_focus};
            }}
        """)
        self.txt_search.setStyleSheet(f"""
            QLineEdit {{
                background-color: {tokens.bg_canvas};
                color: {tokens.text_primary};
                border: 1px solid {tokens.border_default};
                border-radius: 4px;
                padding: {padding};
            }}
            QLineEdit:focus {{
                border-color: {tokens.border_focus};
            }}
        """)