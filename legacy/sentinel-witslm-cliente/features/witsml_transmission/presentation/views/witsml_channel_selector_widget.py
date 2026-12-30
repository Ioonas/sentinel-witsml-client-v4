"""
features/witsml_transmission/presentation/views/witsml_channel_selector_widget.py
Selector de canales y curvas a transmitir vía WITSML SOAP con HmiStatusBadge e Industrial Slate.
Totalmente compatible con WitsmlPanel (channels_changed, tab_selected_signal, channels_selected_signal).
"""
from typing import List, Dict, Any, Optional
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QComboBox, QLineEdit,
    QTableWidget, QTableWidgetItem, QHeaderView, QCheckBox, QPushButton
)
from PySide6.QtCore import Signal, Qt

from ui.styles.density import DensityManager, DensityMetrics
from ui.styles.icons import AppIcon
from ui.styles.icon_provider import IconProvider
from ui.styles.theme_manager import ThemeManager
from ui.styles.tokens import ThemeTokens
from shared.presentation.widgets.hmi_status_badge import HmiStatusBadge, BadgeSeverity


class WitsmlChannelSelectorWidget(QWidget):
    """Pestaña de selección de canales a emitir con casillas masivas y filtro reactivo."""

    # Señal para notificar mutaciones al panel orquestador (marcar sucio el perfil)
    channels_changed = Signal()

    # Señales de cambio de pestaña
    tab_selected_signal = Signal(str)
    tab_changed = tab_selected_signal
    tab_selected = tab_selected_signal

    # Señales de cambio de selección de canales
    channels_selected_signal = Signal(list)
    selection_changed = channels_selected_signal
    selection_changed_signal = channels_selected_signal
    channels_selected = channels_selected_signal

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.theme_manager = ThemeManager()
        self._density_manager = DensityManager()
        self._tokens: ThemeTokens = self.theme_manager.tokens
        self._density: DensityMetrics = self._density_manager.metrics

        self._setup_ui()
        self._apply_theme(self._tokens)
        self.theme_manager.theme_changed.connect(self._apply_theme)
        self._density_manager.density_changed.connect(self.apply_density)

    def _setup_ui(self):
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(6, 6, 6, 6)
        self._layout.setSpacing(8)

        # 1. Barra de Pestaña de Mapeo y Búsqueda
        self._top_bar = QHBoxLayout()
        self.lbl_tab = QLabel("Pestaña de Mapeo:")
        self.lbl_tab.setStyleSheet("font-weight: bold;")
        self._top_bar.addWidget(self.lbl_tab)

        self.cbo_tabs = QComboBox()
        self.cbo_tabs.setMinimumWidth(200)
        self.cbo_tabs.currentIndexChanged.connect(self._on_tab_changed)
        self._top_bar.addWidget(self.cbo_tabs)

        self._top_bar.addSpacing(10)

        self.txt_search = QLineEdit()
        self.txt_search.setPlaceholderText("Buscar curva o mnemónico...")
        self.txt_search.setClearButtonEnabled(True)
        self.txt_search.textChanged.connect(self._filter_table)
        self._top_bar.addWidget(self.txt_search, 1)

        self._layout.addLayout(self._top_bar)

        # 2. Tabla de Selección de Canales
        self.tbl_channels = QTableWidget(0, 5)
        self.tbl_channels.setHorizontalHeaderLabels([
            "Emitir", "Código", "Mnemónico WITSML", "Unidad (UOM)", "Rol Maestro"
        ])
        self.tbl_channels.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.tbl_channels.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.tbl_channels.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.tbl_channels.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.tbl_channels.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.tbl_channels.verticalHeader().setVisible(False)
        self.tbl_channels.setSelectionBehavior(QTableWidget.SelectRows)
        self.tbl_channels.verticalHeader().setDefaultSectionSize(self._density.table_row_height)
        self._layout.addWidget(self.tbl_channels, 1)

        # 3. Botones de Selección Rápida
        self._footer = QHBoxLayout()
        self.btn_select_all = QPushButton(" Marcar Todos")
        self.btn_select_all.clicked.connect(self.select_all)
        self._footer.addWidget(self.btn_select_all)

        self.btn_deselect_all = QPushButton(" Desmarcar Todos")
        self.btn_deselect_all.clicked.connect(self.deselect_all)
        self._footer.addWidget(self.btn_deselect_all)

        self._footer.addStretch()
        self.lbl_stats = QLabel("0 seleccionados de 0 disponibles")
        self._footer.addWidget(self.lbl_stats)
        self._layout.addLayout(self._footer)

    def apply_density(self, metrics: DensityMetrics) -> None:
        self._density = metrics
        self._layout.setContentsMargins(4, 4, 4, 4)
        self._layout.setSpacing(metrics.layout_spacing)
        self._top_bar.setSpacing(metrics.layout_spacing)
        self._footer.setSpacing(metrics.layout_spacing)
        self.cbo_tabs.setMinimumWidth(170 if metrics.is_compact else 200)
        self.tbl_channels.verticalHeader().setDefaultSectionSize(metrics.table_row_height)
        self._apply_theme(self._tokens)

    # -------------------------------------------------------------------------
    # Métodos Públicos Auditados
    # -------------------------------------------------------------------------
    def populate_tabs(self, tab_names: List[str], current_tab: Optional[str] = None, preserve_current: bool = False, **kwargs):
        """Puebla el selector de pestañas preservando la selección si se solicita."""
        previous_tab = self.cbo_tabs.currentText().strip() if preserve_current else None
        target_tab = current_tab or previous_tab

        self.cbo_tabs.blockSignals(True)
        self.cbo_tabs.clear()
        selected_idx = 0

        for i, name in enumerate(tab_names):
            self.cbo_tabs.addItem(str(name))
            if target_tab and str(name) == str(target_tab):
                selected_idx = i

        if self.cbo_tabs.count() > 0:
            self.cbo_tabs.setCurrentIndex(selected_idx)
        self.cbo_tabs.blockSignals(False)

    def set_tabs(self, tab_names: List[str], current_tab: Optional[str] = None, preserve_current: bool = False, **kwargs):
        self.populate_tabs(tab_names, current_tab=current_tab, preserve_current=preserve_current, **kwargs)
        

    def populate_channels(self, channels: List[Dict[str, Any]], preselected_codes: Optional[List[str]] = None):
        """Puebla la tabla de canales a partir de diccionarios u objetos de dominio."""
        selected_set = None
        if preselected_codes is not None:
            selected_set = {
                str(c).replace(".", "").strip().zfill(4)
                for c in preselected_codes if str(c).strip()
            }

        self.tbl_channels.setRowCount(len(channels))

        for row, ch in enumerate(channels):
            if isinstance(ch, dict):
                code = str(ch.get("raw_mnemonic", ch.get("code", ""))).replace(".", "").strip().zfill(4)
                mnem = str(ch.get("witsml_channel", ch.get("witsml_mnemonic", ch.get("mnemonic", ""))))
                uom = str(ch.get("uom", "unitless"))
                is_depth = bool(ch.get("is_depth", ch.get("depth_index") == "Present"))
                is_time = bool(ch.get("is_time", ch.get("time_index") in ("Date Time", "Present")))
                enabled = bool(ch.get("enabled", 1))
            else:
                code = str(getattr(ch, "raw_mnemonic", getattr(ch, "code", ""))).replace(".", "").strip().zfill(4)
                mnem = str(getattr(ch, "witsml_channel", "") or getattr(ch, "witsml_mnemonic", "") or getattr(ch, "mnemonic", ""))
                uom = str(getattr(ch, "uom", "unitless"))
                is_depth = bool(getattr(ch, "is_depth", False) or getattr(ch, "depth_index", "") == "Present")
                is_time = bool(getattr(ch, "is_time", False) or getattr(ch, "time_index", "") in ("Date Time", "Present"))
                enabled = bool(getattr(ch, "enabled", 1))

            # 1. Casilla de verificación
            chk = QCheckBox()
            if selected_set is not None:
                chk.setChecked(code in selected_set)
            else:
                chk.setChecked(enabled)
            chk.stateChanged.connect(self._emit_selection)
            self.tbl_channels.setCellWidget(row, 0, chk)

            # 2. Código WITS0 (se conserva el objeto original para transmitir)
            it_code = QTableWidgetItem(code)
            it_code.setTextAlignment(Qt.AlignCenter)
            it_code.setData(Qt.UserRole, ch)
            self.tbl_channels.setItem(row, 1, it_code)

            # 3. Mnemónico WITSML
            it_mnem = QTableWidgetItem(mnem)
            self.tbl_channels.setItem(row, 2, it_mnem)

            # 4. Unidad (UOM)
            it_uom = QTableWidgetItem(uom)
            it_uom.setTextAlignment(Qt.AlignCenter)
            self.tbl_channels.setItem(row, 3, it_uom)

            # 5. Rol Maestro HMI
            if is_depth:
                badge = HmiStatusBadge("DEPTH INDEX", BadgeSeverity.SUCCESS, AppIcon.INDEX_DEPTH)
            elif is_time:
                badge = HmiStatusBadge("TIME INDEX", BadgeSeverity.INFO, AppIcon.INDEX_TIME)
            else:
                badge = QLabel("-")
                badge.setAlignment(Qt.AlignCenter)
                badge.setStyleSheet(
                    f"color: {self._tokens.text_disabled}; "
                    f"font-size: {self._density.font_size_small}px;"
                )
            self.tbl_channels.setCellWidget(row, 4, badge)

        self._filter_table()
        self._update_stats()

    def set_channels(self, channels: List[Dict[str, Any]], preselected_codes: Optional[List[str]] = None):
        """Alias para populate_channels."""
        self.populate_channels(channels, preselected_codes)

    def get_selected_channels(self) -> List[str]:
        """Retorna la lista de códigos de canales marcados para transmisión."""
        selected = []
        for r in range(self.tbl_channels.rowCount()):
            chk = self.tbl_channels.cellWidget(r, 0)
            if isinstance(chk, QCheckBox) and chk.isChecked():
                it_code = self.tbl_channels.item(r, 1)
                if it_code:
                    selected.append(it_code.text())
        return selected

    def get_selected_channel_codes(self) -> List[str]:
        """Alias de get_selected_channels."""
        return self.get_selected_channels()

    def get_selected_mappings(self) -> List[Any]:
        """Retorna los objetos de mapeo completos de las filas marcadas."""
        selected: List[Any] = []
        for r in range(self.tbl_channels.rowCount()):
            chk = self.tbl_channels.cellWidget(r, 0)
            if isinstance(chk, QCheckBox) and chk.isChecked():
                it_code = self.tbl_channels.item(r, 1)
                if it_code is not None:
                    mapping = it_code.data(Qt.UserRole)
                    if mapping is not None:
                        selected.append(mapping)
        return selected

    def get_selected_mnemonics(self) -> List[str]:
        """Retorna los mnemónicos WITSML de las filas seleccionadas."""
        mnems = []
        for r in range(self.tbl_channels.rowCount()):
            chk = self.tbl_channels.cellWidget(r, 0)
            if isinstance(chk, QCheckBox) and chk.isChecked():
                it_mnem = self.tbl_channels.item(r, 2)
                if it_mnem:
                    mnems.append(it_mnem.text().strip())
        return mnems

    def select_all(self):
        for r in range(self.tbl_channels.rowCount()):
            chk = self.tbl_channels.cellWidget(r, 0)
            if isinstance(chk, QCheckBox):
                chk.setChecked(True)
        self._emit_selection()

    def deselect_all(self):
        for r in range(self.tbl_channels.rowCount()):
            chk = self.tbl_channels.cellWidget(r, 0)
            if isinstance(chk, QCheckBox):
                chk.setChecked(False)
        self._emit_selection()

    # -------------------------------------------------------------------------
    # Métodos Internos
    # -------------------------------------------------------------------------
    def _filter_table(self):
        query = self.txt_search.text().strip().lower()
        for r in range(self.tbl_channels.rowCount()):
            it_code = self.tbl_channels.item(r, 1)
            it_mnem = self.tbl_channels.item(r, 2)
            match = False
            if it_code and query in it_code.text().lower():
                match = True
            elif it_mnem and query in it_mnem.text().lower():
                match = True
            self.tbl_channels.setRowHidden(r, not match)

    def _emit_selection(self):
        self._update_stats()
        # Notificar cambio de lista de canales
        self.channels_selected_signal.emit(self.get_selected_channels())
        # Notificar modificación al panel para activar guardado
        self.channels_changed.emit()

    def _update_stats(self):
        total = self.tbl_channels.rowCount()
        selected_cnt = len(self.get_selected_channels())
        self.lbl_stats.setText(f"{selected_cnt} seleccionados de {total} disponibles")

    def _on_tab_changed(self):
        tab_name = self.cbo_tabs.currentText().strip()
        if tab_name:
            self.tab_selected_signal.emit(tab_name)

    def _apply_theme(self, tokens: ThemeTokens):
        self._tokens = tokens
        self.btn_select_all.setIcon(IconProvider.get_icon(AppIcon.SELECT_ALL, color=tokens.border_focus))
        self.btn_deselect_all.setIcon(IconProvider.get_icon(AppIcon.DESELECT_ALL, color=tokens.text_secondary))
        self.lbl_tab.setStyleSheet(
            f"color: {tokens.text_primary}; font-size: {self._density.font_size}px; "
            "font-weight: bold;"
        )
        self.lbl_stats.setStyleSheet(
            f"color: {tokens.text_secondary}; font-size: {self._density.font_size_small}px; "
            "font-weight: bold;"
        )