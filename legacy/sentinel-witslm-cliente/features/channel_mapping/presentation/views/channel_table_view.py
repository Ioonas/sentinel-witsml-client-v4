"""
features/channel_mapping/presentation/views/channel_table_view.py
Tabla de configuración y visualización de canales WITS0/WITSML.
Aplica autocompletado de mnemónicos, diálogo de resolución de índices maestros,
actualización reactiva de UOM, y tooltips enriquecidos contextuales para UOM y Telemetría.
Alineado con el sistema de diseño Industrial Slate y QtAwesome (cero emojis).
"""
from typing import List, Dict, Any, Optional, Callable
from PySide6.QtWidgets import (
    QTableWidget, QTableWidgetItem, QHeaderView, QWidget,
    QMessageBox, QStyledItemDelegate, QLineEdit, QCompleter
)
from PySide6.QtCore import Qt, Signal, QPoint
from PySide6.QtGui import QColor, QBrush, QFont

from ui.styles.icons import AppIcon
from ui.styles.icon_provider import IconProvider
from ui.styles.theme_manager import ThemeManager
from ui.styles.tokens import ThemeTokens
from features.channel_mapping.domain.models import ChannelMapping
from features.channel_mapping.domain.catalogs import (
    DEFAULT_WITS0_CATALOG, WITSML_STANDARD_MNEMONICS
)
from features.channel_mapping.presentation.views.sparkline_delegate import SparklineDelegate
from shared.domain.uom import convert_value, validate_uom, WITSML_UOMS


class MnemonicItemDelegate(QStyledItemDelegate):
    """Delegado de edición para la columna de mnemónicos con autocompletado estándar."""

    def __init__(self, mnemonic_list: List[str], parent=None):
        super().__init__(parent)
        self.mnemonic_list = mnemonic_list
        self.theme_manager = ThemeManager()

    def createEditor(self, parent: QWidget, option, index):
        editor = QLineEdit(parent)
        tokens = self.theme_manager.tokens

        completer = QCompleter(self.mnemonic_list, editor)
        completer.setCaseSensitivity(Qt.CaseInsensitive)
        completer.setFilterMode(Qt.MatchContains)

        popup = completer.popup()
        popup.setStyleSheet(f"""
            QListView {{
                background-color: {tokens.bg_surface};
                color: {tokens.text_primary};
                border: 1px solid {tokens.border_default};
                border-radius: 4px;
                selection-background-color: {tokens.accent_primary};
                selection-color: #FFFFFF;
                outline: none;
                padding: 2px;
            }}
            QListView::item {{
                min-height: 24px;
                padding: 4px 8px;
            }}
            QListView::item:selected {{
                background-color: {tokens.accent_primary};
                color: #FFFFFF;
            }}
        """)

        editor.setCompleter(completer)
        editor.setStyleSheet(f"""
            QLineEdit {{
                background-color: {tokens.bg_canvas};
                color: {tokens.text_primary};
                border: 1px solid {tokens.border_focus};
                border-radius: 4px;
                padding: 2px 4px;
                font-weight: bold;
            }}
        """)
        return editor

    def setModelData(self, editor: QWidget, model, index):
        if isinstance(editor, QLineEdit):
            text = editor.text().strip().upper()
            model.setData(index, text, Qt.EditRole)
        else:
            super().setModelData(editor, model, index)


class ChannelTableView(QTableWidget):
    """Tabla de canales con representación semántica, micrográficas y roles maestros."""

    context_menu_requested = Signal(QPoint, list)
    delete_requested = Signal(list)
    role_changed = Signal(int, str)
    mapping_edited = Signal()
    user_modified = mapping_edited

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(0, 6, parent)
        self.theme_manager = ThemeManager()
        self._tokens: ThemeTokens = self.theme_manager.tokens
        self._is_populating = False
        self._get_history_cb: Optional[Callable] = None

        self._setup_table()
        self._apply_theme(self._tokens)
        self.theme_manager.theme_changed.connect(self._apply_theme)

    def _setup_table(self):
        self.setHorizontalHeaderLabels([
            "Código WITS0", "Origen Físico", "Mnemónico WITSML", "Unidad (UOM)", "Descripción", "En Vivo / Tendencia"
        ])
        self.setColumnHidden(1, True)

        header = self.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.Stretch)
        header.setSectionResizeMode(5, QHeaderView.ResizeToContents)

        self.verticalHeader().setVisible(False)
        self.setSelectionBehavior(QTableWidget.SelectRows)
        self.setSelectionMode(QTableWidget.ExtendedSelection)

        # Catálogo unificado para el QCompleter
        mnemonic_pool = set(WITSML_STANDARD_MNEMONICS.keys())
        for val in DEFAULT_WITS0_CATALOG.values():
            if isinstance(val, (list, tuple)) and len(val) > 0:
                mnemonic_pool.add(str(val[0]).strip().upper())
        self._mnemonic_catalog = sorted(list(mnemonic_pool))

        # Delegado para autocompletar mnemónicos en Columna 2
        self.setItemDelegateForColumn(2, MnemonicItemDelegate(self._mnemonic_catalog, self))

        # Delegado vectorial de tendencia / valor instantáneo en Columna 5
        self.setItemDelegateForColumn(5, SparklineDelegate(self))
        self.cellClicked.connect(self._on_cell_clicked)
        self.cellDoubleClicked.connect(self._on_cell_clicked)

        # Intercepción de edición manual directa
        self.itemChanged.connect(self._handle_item_changed)

        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self._on_custom_context_menu)

    def _on_cell_clicked(self, row: int, col: int):
        if col == 5:
            it = self.item(row, 5)
            if it:
                current_mode = bool(it.data(Qt.UserRole + 1))
                it.setData(Qt.UserRole + 1, not current_mode)
                self.viewport().update()

    def _on_custom_context_menu(self, pos: QPoint):
        selected_rows = sorted(list(set(idx.row() for idx in self.selectedIndexes())))
        if not selected_rows:
            item = self.itemAt(pos)
            if item:
                selected_rows = [item.row()]
                self.selectRow(item.row())

        if selected_rows:
            global_pos = self.viewport().mapToGlobal(pos)
            self.context_menu_requested.emit(global_pos, selected_rows)

    def populate_mappings(self, mappings: List[Any], get_history_cb: Optional[Callable] = None):
        self._is_populating = True
        self._get_history_cb = get_history_cb
        try:
            self.setRowCount(len(mappings))
            for r, m in enumerate(mappings):
                m_dict = m if isinstance(m, dict) else (getattr(m, '__dict__', {}) or {})
                self.render_mapping_row(r, m_dict, get_history_cb=get_history_cb)
            self.update_all_rows_styling()
        finally:
            self._is_populating = False

    def render_mapping_row(self, row: int, mapping_data: Dict[str, Any], get_history_cb: Optional[Callable] = None):
        tokens = self._tokens
        if get_history_cb is not None:
            self._get_history_cb = get_history_cb

        code = str(mapping_data.get("raw_mnemonic", mapping_data.get("code", ""))).zfill(4)
        src_raw = mapping_data.get("source_raw_mnemonic") or ""
        mnem = str(mapping_data.get("witsml_mnemonic", mapping_data.get("witsml_channel", mapping_data.get("mnemonic", ""))))
        uom = str(mapping_data.get("uom", "unitless")).strip()
        desc = str(mapping_data.get("description", ""))

        is_depth = bool(mapping_data.get("is_depth") or mapping_data.get("depth_index") == "Present")
        is_time = bool(mapping_data.get("is_time") or mapping_data.get("time_index") == "Present")
        has_routing = bool(src_raw and src_raw != code)
        is_converted = bool(mapping_data.get("is_converted", False))
        offset_val = float(mapping_data.get("offset", 0.0) or 0.0)

        # 0. Código WITS0
        it_code = QTableWidgetItem(code)
        it_code.setTextAlignment(Qt.AlignCenter)
        it_code.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        if has_routing:
            it_code.setIcon(IconProvider.get_icon(AppIcon.REROUTED_CHANNEL, color=tokens.semantic_warning))
            it_code.setForeground(QBrush(QColor(tokens.semantic_warning)))
            it_code.setToolTip(f"Canal re-enrutado: adquiere telemetría física desde {src_raw}")
        else:
            it_code.setIcon(IconProvider.get_icon(AppIcon.NAV_CONNECTIONS, color=tokens.border_focus))
            it_code.setForeground(QBrush(QColor(tokens.text_primary)))
            it_code.setToolTip(f"Canal nativo WITS0: {code}")
        self.setItem(row, 0, it_code)

        # 1. Origen Físico
        it_src = QTableWidgetItem(src_raw if has_routing else code)
        it_src.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        self.setItem(row, 1, it_src)

        # 2. Mnemónico WITSML
        it_mnem = QTableWidgetItem(mnem)
        it_mnem.setTextAlignment(Qt.AlignVCenter | Qt.AlignLeft)
        it_mnem.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsEditable)
        it_mnem.setData(Qt.UserRole + 7, mnem)
        font_mnem = it_mnem.font()

        if is_depth:
            it_mnem.setIcon(IconProvider.get_icon(AppIcon.INDEX_DEPTH, color=tokens.semantic_success))
            it_mnem.setForeground(QBrush(QColor(tokens.semantic_success)))
            font_mnem.setBold(True)
            it_mnem.setFont(font_mnem)
            it_mnem.setToolTip(f"Índice de Profundidad Maestro: {mnem} [{code}]")
            it_mnem.setData(Qt.UserRole + 2, "depth")
        elif is_time:
            it_mnem.setIcon(IconProvider.get_icon(AppIcon.INDEX_TIME, color=tokens.semantic_info))
            it_mnem.setForeground(QBrush(QColor(tokens.semantic_info)))
            font_mnem.setBold(True)
            it_mnem.setFont(font_mnem)
            it_mnem.setToolTip(f"Índice de Tiempo Maestro: {mnem} [{code}]")
            it_mnem.setData(Qt.UserRole + 2, "time")
        else:
            it_mnem.setData(Qt.DecorationRole, None)
            it_mnem.setForeground(QBrush(QColor(tokens.text_primary)))
            font_mnem.setBold(False)
            it_mnem.setFont(font_mnem)
            it_mnem.setToolTip(f"Curva WITSML: {mnem}")
            it_mnem.setData(Qt.UserRole + 2, "none")

        it_mnem.setData(Qt.UserRole + 1, has_routing)
        self.setItem(row, 2, it_mnem)

        # 3. Unidad (UOM)
        it_uom = QTableWidgetItem(uom)
        it_uom.setTextAlignment(Qt.AlignCenter)
        it_uom.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsEditable)
        it_uom.setData(Qt.UserRole, uom)
        if is_converted:
            it_uom.setIcon(IconProvider.get_icon(AppIcon.SETTINGS, color=tokens.semantic_warning))
            it_uom.setForeground(QBrush(QColor(tokens.semantic_warning)))
            it_uom.setData(Qt.UserRole + 4, {
                "is_converted": True,
                "target_uom": uom,
                "base_uom": mapping_data.get("base_uom", uom)
            })
        else:
            it_uom.setData(Qt.DecorationRole, None)
            it_uom.setForeground(QBrush(QColor(tokens.text_secondary)))
            it_uom.setData(Qt.UserRole + 4, None)
        self.setItem(row, 3, it_uom)

        # 4. Descripción
        it_desc = QTableWidgetItem(desc)
        it_desc.setTextAlignment(Qt.AlignVCenter | Qt.AlignLeft)
        it_desc.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsEditable)
        it_desc.setForeground(QBrush(QColor(tokens.text_secondary)))
        self.setItem(row, 4, it_desc)

        # 5. En Vivo / Tendencia
        it_spark = QTableWidgetItem()
        it_spark.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        effective_code = src_raw if has_routing else code
        conv_payload = it_uom.data(Qt.UserRole + 4) if is_converted else None

        history = self._get_transformed_history(
            effective_code, conv_payload, self._get_history_cb, offset=offset_val
        )
        it_spark.setData(Qt.UserRole, history)
        it_spark.setData(Qt.UserRole + 1, False)
        it_spark.setData(Qt.UserRole + 3, uom)
        it_spark.setData(Qt.UserRole + 5, offset_val)
        it_spark.setData(Qt.UserRole + 6, abs(offset_val) > 1e-5)
        self.setItem(row, 5, it_spark)

        # Actualizar tooltips contextuales sincronizados
        self._refresh_channel_tooltips(row)

    def _refresh_channel_tooltips(self, row: int) -> None:
        """Actualiza y sincroniza los tooltips de las columnas 3 (UOM) y 5 (En Vivo) sin emojis."""
        it_uom = self.item(row, 3)
        it_spark = self.item(row, 5)
        if not it_uom or not it_spark:
            return

        uom_str = it_uom.text().strip()
        conv_payload = it_uom.data(Qt.UserRole + 4) or {}
        is_conv = bool(conv_payload.get("is_converted", False))
        base_uom = str(conv_payload.get("base_uom", uom_str)).strip()
        target_uom = str(conv_payload.get("target_uom", uom_str)).strip()

        offset_val = float(it_spark.data(Qt.UserRole + 5) or 0.0)
        has_offset = abs(offset_val) > 1e-5
        sign = "+" if offset_val > 0 else ""

        factor = 1.0
        equiv_str = ""
        if is_conv:
            f_calc = convert_value(1.0, base_uom, target_uom)
            if f_calc is not None:
                factor = f_calc
                equiv_val = convert_value(100.0, base_uom, target_uom)
                if equiv_val is not None:
                    equiv_str = f" (100 {base_uom} = {equiv_val:.4f} {target_uom})"

        # 1. Tooltip Columna 3 (UOM)
        if not is_conv:
            it_uom.setToolTip(f"<b>Unidad Activa:</b> {uom_str}")
        else:
            offset_line = f"<br>• Offset Aplicado: <b>{sign}{offset_val:.3f} {base_uom}</b>" if has_offset else ""
            it_uom.setToolTip(
                f"<b>Conversión de Unidades Activa</b><br>"
                f"• Unidad de Origen: <b>{base_uom}</b><br>"
                f"• Conversión a: <b>{target_uom}</b><br>"
                f"• Factor de Escala: <b>×{factor:.6g}</b>{equiv_str}"
                f"{offset_line}<br>"
                f"<i>Regla: V_final = convert(V_raw + Offset)</i>"
            )

        # 2. Tooltip Columna 5 (En Vivo / Tendencia)
        offset_info = f"• Offset de Calibración: <b>{sign}{offset_val:.3f} {uom_str}</b><br>" if has_offset else ""
        conv_info = ""
        if is_conv:
            conv_info = f"• Conversión Activa: <b>{base_uom} ➔ {target_uom}</b> (Factor: ×{factor:.6g})<br>"
            if has_offset:
                conv_info += f"• Regla de Cálculo: <b>(V_raw {sign}{offset_val:.3f}) × {factor:.6g}</b><br>"

        it_spark.setToolTip(
            f"<b>Telemetría en Vivo y Tendencia</b><br>"
            f"{offset_info}"
            f"• Unidad Activa: <b>{uom_str}</b><br>"
            f"{conv_info}"
            f"<i>Clic para alternar entre micrográfica y lectura numérica.</i>"
        )

    def apply_channel_offset(self, row: int, offset_val: float):
        """Asigna el offset numérico, recalcula la serie histórica y actualiza los tooltips."""
        it_spark = self.item(row, 5)
        it_uom = self.item(row, 3)
        it_code = self.item(row, 0)
        it_src = self.item(row, 1)
        if not it_spark:
            return

        has_offset = abs(offset_val) > 1e-5
        it_spark.setData(Qt.UserRole + 5, offset_val)
        it_spark.setData(Qt.UserRole + 6, has_offset)

        code = it_code.text().strip() if it_code else "0000"
        src_raw = it_src.text().strip() if it_src else ""
        effective_code = src_raw if (src_raw and src_raw != code and src_raw != "-") else code
        conv_payload = it_uom.data(Qt.UserRole + 4) if it_uom else None

        new_history = self._get_transformed_history(
            effective_code, conv_payload, self._get_history_cb, offset=offset_val
        )
        it_spark.setData(Qt.UserRole, new_history)

        self._refresh_channel_tooltips(row)
        self.viewport().update()

    def apply_uom_conversion(self, row: int, conv_dict: Dict[str, Any], get_history_cb: Optional[Callable] = None):
        """Aplica la conversión de UOM, actualiza la telemetría viva y refresca tooltips."""
        if get_history_cb is not None:
            self._get_history_cb = get_history_cb

        it_uom = self.item(row, 3)
        it_spark = self.item(row, 5)
        it_code = self.item(row, 0)
        it_src = self.item(row, 1)

        raw_target = conv_dict.get("target_uom", it_uom.text() if it_uom else "unitless")
        target_uom = str(raw_target).strip()
        is_conv = bool(conv_dict.get("is_converted", True))

        self._is_populating = True
        try:
            if it_uom:
                it_uom.setText(target_uom)
                it_uom.setData(Qt.UserRole + 4, conv_dict if is_conv else None)
                if is_conv:
                    it_uom.setIcon(IconProvider.get_icon(AppIcon.SETTINGS, color=self._tokens.semantic_warning))
                    it_uom.setForeground(QBrush(QColor(self._tokens.semantic_warning)))
                else:
                    it_uom.setData(Qt.DecorationRole, None)
                    it_uom.setForeground(QBrush(QColor(self._tokens.text_secondary)))

            if it_spark:
                it_spark.setData(Qt.UserRole + 3, target_uom)
                offset_val = float(it_spark.data(Qt.UserRole + 5) or 0.0)

                code = it_code.text().strip() if it_code else "0000"
                src_raw = it_src.text().strip() if it_src else ""
                effective_code = src_raw if (src_raw and src_raw != code and src_raw != "-") else code

                transformed_history = self._get_transformed_history(
                    effective_code, conv_dict if is_conv else None, self._get_history_cb, offset=offset_val
                )
                it_spark.setData(Qt.UserRole, transformed_history)
        finally:
            self._is_populating = False

        self._refresh_channel_tooltips(row)
        self.update_all_rows_styling()
        self.mapping_edited.emit()

    def _handle_item_changed(self, item: QTableWidgetItem):
        """Distribuye la gestión de edición manual a su manejador correspondiente."""
        if self._is_populating:
            return
        col = item.column()
        if col == 2:
            self._handle_mnemonic_cell_edited(item)
        elif col == 3:
            self._handle_uom_cell_edited(item)

    def _handle_mnemonic_cell_edited(self, item: QTableWidgetItem):
        """Gestiona la modificación del mnemónico y resuelve conflictos con índices maestros sin emojis."""
        row = item.row()
        raw_mnem = item.text().strip().upper()
        old_mnem = str(item.data(Qt.UserRole + 7) or "").strip().upper()
        role = item.data(Qt.UserRole + 2) or "none"

        if raw_mnem == old_mnem:
            if item.text() != raw_mnem:
                self._is_populating = True
                try:
                    item.setText(raw_mnem)
                finally:
                    self._is_populating = False
            return

        if role in ("depth", "time"):
            role_label = "Profundidad (DEPTH)" if role == "depth" else "Tiempo (DATE_TIME)"
            tokens = self._tokens

            msg = QMessageBox(self)
            msg.setWindowTitle("Conflicto de Índice Maestro WITSML")
            msg.setIcon(QMessageBox.Warning)
            msg.setText(
                f"<b>El canal '{old_mnem}' está designado como Índice Maestro de {role_label}.</b><br><br>"
                f"Ha modificado el mnemónico de la curva a: <b>'{raw_mnem}'</b>.<br><br>"
                f"¿Cómo desea resolver la asignación del índice maestro?"
            )

            btn_keep = msg.addButton(f"Conservar como Índice ({raw_mnem})", QMessageBox.ActionRole)
            btn_demote = msg.addButton("Quitar Rol de Índice (Canal Regular)", QMessageBox.ActionRole)
            btn_cancel = msg.addButton("Cancelar Modificación", QMessageBox.RejectRole)

            msg.exec()
            clicked = msg.clickedButton()

            if clicked == btn_cancel:
                self._is_populating = True
                try:
                    item.setText(old_mnem)
                finally:
                    self._is_populating = False
                return

            elif clicked == btn_demote:
                self._is_populating = True
                try:
                    item.setText(raw_mnem)
                    item.setData(Qt.UserRole + 7, raw_mnem)
                    item.setData(Qt.UserRole + 2, "none")
                    item.setData(Qt.DecorationRole, None)
                    item.setForeground(QBrush(QColor(tokens.text_primary)))
                    font = item.font()
                    font.setBold(False)
                    item.setFont(font)
                    item.setToolTip(f"Curva WITSML: {raw_mnem}")
                finally:
                    self._is_populating = False
                self.role_changed.emit(row, "none")
                self.mapping_edited.emit()
                return

            else:  # btn_keep
                self._is_populating = True
                try:
                    item.setText(raw_mnem)
                    item.setData(Qt.UserRole + 7, raw_mnem)
                    if role == "depth":
                        item.setIcon(IconProvider.get_icon(AppIcon.INDEX_DEPTH, color=tokens.semantic_success))
                        item.setForeground(QBrush(QColor(tokens.semantic_success)))
                        item.setToolTip(f"Índice de Profundidad Maestro: {raw_mnem}")
                    else:
                        item.setIcon(IconProvider.get_icon(AppIcon.INDEX_TIME, color=tokens.semantic_info))
                        item.setForeground(QBrush(QColor(tokens.semantic_info)))
                        item.setToolTip(f"Índice de Tiempo Maestro: {raw_mnem}")
                finally:
                    self._is_populating = False
                self.role_changed.emit(row, role)
                self.mapping_edited.emit()
                return

        # Canal regular sin rol maestro
        self._is_populating = True
        try:
            item.setText(raw_mnem)
            item.setData(Qt.UserRole + 7, raw_mnem)
            item.setToolTip(f"Curva WITSML: {raw_mnem}")
        finally:
            self._is_populating = False
        self.mapping_edited.emit()

    def _handle_uom_cell_edited(self, item: QTableWidgetItem):
        """Gestiona la modificación directa de UOM distinguiendo canales con y sin conversión activa."""
        row = item.row()
        raw_typed = item.text().strip()

        current_conv = item.data(Qt.UserRole + 4) or {}
        had_active_conversion = bool(current_conv.get("is_converted", False))
        prev_target = str(current_conv.get("target_uom", "")).strip()
        base_uom = current_conv.get("base_uom", "")

        # 1. Caso: El canal posee una conversión activa previa
        if had_active_conversion:
            if raw_typed == prev_target:
                return

            it_mnem = self.item(row, 2)
            mnem_str = it_mnem.text().strip() if it_mnem else f"Canal {row + 1}"

            msg = QMessageBox(self)
            msg.setWindowTitle("Modificación Manual en Canal con Conversión Activa")
            msg.setIcon(QMessageBox.Warning)
            msg.setText(
                f"<b>El canal '{mnem_str}' tiene una conversión activa:</b><br><br>"
                f"• Unidad Base (Sensor): <b>{base_uom}</b><br>"
                f"• Unidad Transmitida Actual: <b>{prev_target}</b><br><br>"
                f"Usted ha ingresado manualmente: <b>'{raw_typed}'</b>.<br><br>"
                f"¿Desea fijar '{raw_typed}' como la nueva unidad base del sensor, convertir matemáticamente hacia ella o cancelar?"
            )
            btn_base = msg.addButton("Fijar como Nueva Base", QMessageBox.ActionRole)
            btn_conv = msg.addButton(f"Convertir hacia {raw_typed}", QMessageBox.ActionRole)
            btn_cancel = msg.addButton("Cancelar", QMessageBox.RejectRole)

            msg.exec()
            clicked = msg.clickedButton()

            if clicked == btn_cancel:
                self._is_populating = True
                try:
                    item.setText(prev_target)
                finally:
                    self._is_populating = False
                return

            elif clicked == btn_conv:
                ok_dst, clean_dst = validate_uom(raw_typed)
                def_b = WITSML_UOMS.get(base_uom, {})
                def_d = WITSML_UOMS.get(clean_dst, {})

                if not ok_dst or def_b.get("base") != def_d.get("base"):
                    QMessageBox.critical(
                        self,
                        "Incompatibilidad Dimensional",
                        f"No se puede convertir de '{base_uom}' a '{raw_typed}'. Pertenecen a magnitudes físicas distintas."
                    )
                    self._is_populating = True
                    try:
                        item.setText(prev_target)
                    finally:
                        self._is_populating = False
                    return

                new_payload = {
                    "base_uom": base_uom,
                    "target_uom": clean_dst,
                    "is_converted": (base_uom != clean_dst),
                    "is_manual": True
                }
                self.apply_uom_conversion(row, new_payload, self._get_history_cb)
                return

        # 2. Caso: Canal sin conversión activa previa -> La unidad escrita es la nueva unidad nativa
        ok_uom, clean_uom = validate_uom(raw_typed)
        native_unit = clean_uom if ok_uom else (raw_typed or "unitless")

        self._is_populating = True
        try:
            item.setText(native_unit)
            item.setData(Qt.UserRole, native_unit)
            item.setData(Qt.UserRole + 4, None)
            item.setData(Qt.DecorationRole, None)
            item.setForeground(QBrush(QColor(self._tokens.text_secondary)))

            it_spark = self.item(row, 5)
            if it_spark:
                it_spark.setData(Qt.UserRole + 3, native_unit)
                offset_val = float(it_spark.data(Qt.UserRole + 5) or 0.0)
                self.apply_channel_offset(row, offset_val)
        finally:
            self._is_populating = False

        self._refresh_channel_tooltips(row)
        self.update_all_rows_styling()
        self.mapping_edited.emit()

    def _get_transformed_history(
        self,
        code: str,
        conv_data: Optional[Dict[str, Any]],
        get_history_cb: Optional[Callable],
        offset: float = 0.0
    ) -> List[float]:
        if not get_history_cb:
            return []
        raw_vals = get_history_cb(code) or []
        res = []

        base_uom = conv_data.get("base_uom") if conv_data else None
        target_uom = conv_data.get("target_uom") if conv_data else None
        is_converted = bool(conv_data and conv_data.get("is_converted") and base_uom and target_uom and base_uom != target_uom)

        for val in raw_vals:
            try:
                f_val = float(val)
            except (ValueError, TypeError):
                continue

            if abs(f_val - (-999.25)) < 1e-4:
                res.append(-999.25)
                continue

            v_adjusted = f_val + offset
            if is_converted:
                cv = convert_value(v_adjusted, base_uom, target_uom)
                res.append(cv if cv is not None else v_adjusted)
            else:
                res.append(v_adjusted)

        return res

    def set_index_role(self, target_row: int, role: str):
        tokens = self._tokens

        if role == "time":
            for r in range(self.rowCount()):
                if r != target_row:
                    it = self.item(r, 2)
                    if it and it.data(Qt.UserRole + 2) == "time":
                        it.setData(Qt.UserRole + 2, "none")
                        it.setData(Qt.DecorationRole, None)
                        it.setForeground(QBrush(QColor(tokens.text_primary)))
                        font = it.font()
                        font.setBold(False)
                        it.setFont(font)
                        it.setToolTip(f"Curva WITSML: {it.text()}")

        it_target = self.item(target_row, 2)
        if not it_target:
            return

        font = it_target.font()
        mnem_txt = it_target.text()

        if role == "depth":
            it_target.setData(Qt.UserRole + 2, "depth")
            it_target.setIcon(IconProvider.get_icon(AppIcon.INDEX_DEPTH, color=tokens.semantic_success))
            it_target.setForeground(QBrush(QColor(tokens.semantic_success)))
            font.setBold(True)
            it_target.setFont(font)
            it_target.setToolTip(f"Índice de Profundidad Maestro: {mnem_txt}")
        elif role == "time":
            it_target.setData(Qt.UserRole + 2, "time")
            it_target.setIcon(IconProvider.get_icon(AppIcon.INDEX_TIME, color=tokens.semantic_info))
            it_target.setForeground(QBrush(QColor(tokens.semantic_info)))
            font.setBold(True)
            it_target.setFont(font)
            it_target.setToolTip(f"Índice de Tiempo Maestro: {mnem_txt}")
        else:
            it_target.setData(Qt.UserRole + 2, "none")
            it_target.setData(Qt.DecorationRole, None)
            it_target.setForeground(QBrush(QColor(tokens.text_primary)))
            font.setBold(False)
            it_target.setFont(font)
            it_target.setToolTip(f"Curva WITSML: {mnem_txt}")

        self.viewport().update()
        self.role_changed.emit(target_row, role)
        self.mapping_edited.emit()

    def apply_routing(self, row: int, new_src: Optional[str], target_code: str, mnemonic: str):
        it_code = self.item(row, 0)
        it_src = self.item(row, 1)
        it_mnem = self.item(row, 2)

        has_routing = bool(new_src and new_src != target_code)
        if it_src:
            it_src.setText(new_src or target_code)
        if it_mnem:
            it_mnem.setData(Qt.UserRole + 1, has_routing)

        self.update_all_rows_styling()
        self.mapping_edited.emit()

    def clear_routing(self, rows: List[int]):
        for r in rows:
            it_code = self.item(r, 0)
            it_src = self.item(r, 1)
            it_mnem = self.item(r, 2)
            if it_code and it_src:
                code = it_code.text().strip()
                it_src.setText(code)
            if it_mnem:
                it_mnem.setData(Qt.UserRole + 1, False)
        self.update_all_rows_styling()
        self.mapping_edited.emit()

    def extract_mappings_from_view(self, connection_id: int, tab_name: str) -> List[ChannelMapping]:
        mappings = []
        for r in range(self.rowCount()):
            it_code = self.item(r, 0)
            it_src = self.item(r, 1)
            it_mnem = self.item(r, 2)
            it_uom = self.item(r, 3)
            it_desc = self.item(r, 4)
            it_spark = self.item(r, 5)

            code = it_code.text().strip() if it_code else "0000"
            src_val = it_src.text().strip() if it_src else None
            src_raw = src_val if (src_val and src_val != code) else None
            role = it_mnem.data(Qt.UserRole + 2) if it_mnem else "none"
            offset_val = float(it_spark.data(Qt.UserRole + 5) or 0.0) if it_spark else 0.0

            clean_uom = it_uom.text().strip() if it_uom else "unitless"

            mappings.append(ChannelMapping(
                id=None,
                connection_id=connection_id,
                tab_name=tab_name,
                raw_mnemonic=code,
                source_raw_mnemonic=src_raw,
                witsml_channel=it_mnem.text().strip() if it_mnem else "",
                uom=clean_uom,
                description=it_desc.text().strip() if it_desc else "",
                offset=offset_val,
                depth_index="Present" if role == "depth" else "Not Present",
                time_index="Present" if role == "time" else "Not Present"
            ))
        return mappings

    def apply_filter(self, query: str, mode: int = 0, get_history_cb: Optional[Callable] = None, has_channel_cb: Optional[Callable] = None, **kwargs):
        q = query.strip().lower()
        for r in range(self.rowCount()):
            it_code = self.item(r, 0)
            it_mnem = self.item(r, 2)
            it_desc = self.item(r, 4)

            code_txt = it_code.text().lower() if it_code else ""
            mnem_txt = it_mnem.text().lower() if it_mnem else ""
            desc_txt = it_desc.text().lower() if it_desc else ""

            match_text = (q in code_txt or q in mnem_txt or q in desc_txt) if q else True
            match_mode = True

            if mode == 1:
                if has_channel_cb and it_code:
                    match_mode = has_channel_cb(it_code.text().strip())
            elif mode == 2:
                it_m = self.item(r, 2)
                match_mode = bool(it_m and it_m.data(Qt.UserRole + 1))

            self.setRowHidden(r, not (match_text and match_mode))

    def update_all_rows_styling(self):
        tokens = self._tokens
        for r in range(self.rowCount()):
            it_c = self.item(r, 0)
            it_m = self.item(r, 2)
            has_routing = it_m.data(Qt.UserRole + 1) if it_m else False

            if it_c:
                it_c.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                if has_routing:
                    it_c.setIcon(IconProvider.get_icon(AppIcon.REROUTED_CHANNEL, color=tokens.semantic_warning))
                    it_c.setForeground(QBrush(QColor(tokens.semantic_warning)))
                else:
                    it_c.setIcon(IconProvider.get_icon(AppIcon.NAV_CONNECTIONS, color=tokens.border_focus))
                    it_c.setForeground(QBrush(QColor(tokens.text_primary)))

            if it_m:
                role = it_m.data(Qt.UserRole + 2) or "none"
                font = it_m.font()
                if role == "depth":
                    it_m.setIcon(IconProvider.get_icon(AppIcon.INDEX_DEPTH, color=tokens.semantic_success))
                    it_m.setForeground(QBrush(QColor(tokens.semantic_success)))
                    font.setBold(True)
                elif role == "time":
                    it_m.setIcon(IconProvider.get_icon(AppIcon.INDEX_TIME, color=tokens.semantic_info))
                    it_m.setForeground(QBrush(QColor(tokens.semantic_info)))
                    font.setBold(True)
                else:
                    it_m.setData(Qt.DecorationRole, None)
                    it_m.setForeground(QBrush(QColor(tokens.text_primary)))
                    font.setBold(False)
                it_m.setFont(font)

            it_u = self.item(r, 3)
            if it_u:
                is_conv = (it_u.data(Qt.UserRole + 4) is not None)
                if is_conv:
                    it_u.setIcon(IconProvider.get_icon(AppIcon.SETTINGS, color=tokens.semantic_warning))
                    it_u.setForeground(QBrush(QColor(tokens.semantic_warning)))
                else:
                    it_u.setData(Qt.DecorationRole, None)
                    it_u.setForeground(QBrush(QColor(tokens.text_secondary)))

            it_d = self.item(r, 4)
            if it_d:
                it_d.setForeground(QBrush(QColor(tokens.text_secondary)))

            it_s = self.item(r, 5)
            if it_s:
                it_s.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)

            # Sincronizar tooltips en todas las filas
            self._refresh_channel_tooltips(r)

        self.viewport().update()

    def _apply_theme(self, tokens: ThemeTokens):
        self._tokens = tokens
        self.setStyleSheet(f"""
            QTableWidget {{
                background-color: {tokens.bg_surface};
                color: {tokens.text_primary};
                border: 1px solid {tokens.border_default};
                gridline-color: {tokens.border_subtle};
                selection-background-color: {tokens.accent_primary};
                selection-color: #FFFFFF;
            }}
            QHeaderView::section {{
                background-color: {tokens.bg_elevated};
                color: {tokens.text_secondary};
                font-weight: bold;
                border: 1px solid {tokens.border_default};
                padding: 5px;
            }}
            QTableWidget::item:selected {{
                background-color: {tokens.accent_primary};
                color: #FFFFFF;
            }}
        """)
        self.update_all_rows_styling()