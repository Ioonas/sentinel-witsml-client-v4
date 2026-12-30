"""
features/channel_mapping/presentation/dialogs/routing_dialogs.py
Diálogo modal para asignación y re-enrutamiento físico de canales WITS0.
Detecta canales activos desde el buffer de la conexión, previene auto-bucles
y permite entrada manual asistida. Alineado con Industrial Slate.
"""
import re
from typing import Dict, Any, List, Optional, Union
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QComboBox, QFrame, QMessageBox
)
from PySide6.QtCore import Qt, QRegularExpression
from PySide6.QtGui import QRegularExpressionValidator

from shared.presentation.dialogs.base_dialog import BaseIndustrialDialog
from ui.styles.icons import AppIcon
from ui.styles.icon_provider import IconProvider
from ui.styles.tokens import ThemeTokens


class RoutingConfigDialog(BaseIndustrialDialog):
    """
    Diálogo modal de re-enrutamiento físico WITS0.
    - Detecta de forma robusta los canales físicos con actividad en la conexión.
    - Soporta múltiples formatos de active_channels / available_channels.
    - Previene conflictos y auto-bucles.
    """

    def __init__(
        self,
        target_code: str,
        current_source: Optional[str] = "",
        mnemonic: str = "",
        parent: Optional[QWidget] = None,
        active_channels: Optional[Any] = None,
        existing_tab_sources: Optional[List[str]] = None,
        **kwargs
    ):
        self.target_code = str(target_code).replace(" 🔀", "").strip().zfill(4)
        raw_source = current_source or kwargs.get("current_source_raw", "")
        self.current_source = str(raw_source).strip().zfill(4) if (raw_source and raw_source != "-") else ""
        self.mnemonic = mnemonic or kwargs.get("target_mnemonic", "")

        # Normalización polimórfica de canales activos
        incoming_signals = active_channels or kwargs.get("available_channels") or kwargs.get("available_raw_codes") or {}
        self.active_channels: Dict[str, float] = {}

        if isinstance(incoming_signals, dict):
            for k, v in incoming_signals.items():
                try:
                    self.active_channels[str(k).strip().zfill(4)] = float(v) if v is not None else 0.0
                except (ValueError, TypeError):
                    self.active_channels[str(k).strip().zfill(4)] = 0.0
        elif isinstance(incoming_signals, (list, tuple, set)):
            for item in incoming_signals:
                if isinstance(item, dict):
                    code = str(item.get("code", "")).strip().zfill(4)
                    val = float(item.get("value", 0.0))
                    if code:
                        self.active_channels[code] = val
                elif isinstance(item, (tuple, list)) and len(item) >= 2:
                    code = str(item[0]).strip().zfill(4)
                    try:
                        val = float(item[1])
                    except (ValueError, TypeError):
                        val = 0.0
                    self.active_channels[code] = val
                elif item is not None:
                    code = str(item).strip().zfill(4)
                    if code:
                        self.active_channels[code] = 0.0

        self.existing_tab_sources: List[str] = [
            str(s).strip().zfill(4) for s in (existing_tab_sources or [])
            if str(s).strip() and str(s).strip() != self.target_code
        ]

        self.selected_source_result: Optional[str] = None

        super().__init__(
            title=f"Re-enrutar Canal Físico - {self.target_code}",
            subtitle="Asigne una entrada física WITS0 alternativa o seleccione una señal activa.",
            icon_ref=AppIcon.REROUTED_CHANNEL,
            parent=parent
        )

        self.setFixedWidth(500)
        self._setup_routing_ui()
        self._apply_dialog_theme(self.theme_manager.tokens)

    def _setup_routing_ui(self):
        root = self.content_layout
        tok = self.theme_manager.tokens

        # 1. Cabecera Informativa
        header_frame = QFrame(self)
        header_frame.setStyleSheet(f"""
            QFrame {{
                background-color: {tok.bg_surface};
                border: 1px solid {tok.border_default};
                border-radius: 6px;
                padding: 10px;
            }}
            QLabel {{
                background-color: transparent;
            }}
        """)
        h_lay = QVBoxLayout(header_frame)
        h_lay.setContentsMargins(8, 8, 8, 8)
        h_lay.setSpacing(4)

        lbl_target = QLabel(
            f"<b>Canal Destino:</b> <code style='color:{tok.border_focus};'>{self.target_code}</code> "
            f"<span style='color:{tok.text_secondary};'>({self.mnemonic or 'Curva'})</span>",
            header_frame
        )
        lbl_target.setStyleSheet("font-size: 12px;")
        h_lay.addWidget(lbl_target)

        curr_txt = f"{self.current_source} (Re-enrutado)" if self.current_source else f"{self.target_code} (Nativo)"
        lbl_curr = QLabel(
            f"<b>Origen Físico Actual:</b> <span style='color:{tok.semantic_warning if self.current_source else tok.text_secondary};'>{curr_txt}</span>",
            header_frame
        )
        lbl_curr.setStyleSheet("font-size: 11px;")
        h_lay.addWidget(lbl_curr)
        root.addWidget(header_frame)

        # 2. Selector de Fuentes Físicas Activas
        sel_frame = QFrame(self)
        sel_frame.setStyleSheet(f"""
            QFrame {{
                background-color: {tok.bg_surface};
                border: 1px solid {tok.border_default};
                border-radius: 6px;
                padding: 10px;
            }}
            QLabel {{
                background-color: transparent;
            }}
        """)
        s_lay = QVBoxLayout(sel_frame)
        s_lay.setContentsMargins(8, 8, 8, 8)
        s_lay.setSpacing(8)

        lbl_src_title = QLabel("<b>Seleccionar Sensor Físico Entrante:</b>", sel_frame)
        lbl_src_title.setStyleSheet("font-size: 12px;")
        s_lay.addWidget(lbl_src_title)

        self.cbo_sources = QComboBox(sel_frame)
        self.cbo_sources.setStyleSheet(f"""
            QComboBox {{
                background-color: {tok.bg_canvas};
                border: 1px solid {tok.border_default};
                border-radius: 4px;
                color: {tok.text_primary};
                padding: 6px 10px;
                font-weight: bold;
            }}
            QComboBox:focus {{
                border-color: {tok.border_focus};
            }}
        """)

        # Opción predeterminada: Nativo
        self.cbo_sources.addItem(f"Canal Nativo ({self.target_code})", userData="__NATIVE__")

        # Canales activos ordenados
        active_sorted = sorted(self.active_channels.keys())
        for code in active_sorted:
            if code != self.target_code:
                val = self.active_channels.get(code, 0.0)
                txt_item = f"Canal {code} (Activo en vivo: {val:.2f})" if val != 0.0 else f"Canal {code} (Activo en vivo)"
                self.cbo_sources.addItem(txt_item, userData=code)

        # Opción manual
        self.cbo_sources.addItem("Ingresar código de sensor manualmente...", userData="__MANUAL__")
        self.cbo_sources.currentIndexChanged.connect(self._on_source_combo_changed)
        s_lay.addWidget(self.cbo_sources)

        # Campo para código manual
        self.txt_manual = QLineEdit(sel_frame)
        self.txt_manual.setPlaceholderText("Ingrese código WITS0 de 4 dígitos (ej. 0115)")
        self.txt_manual.setMaxLength(4)
        validator = QRegularExpressionValidator(QRegularExpression(r"^\d{4}$"), self)
        self.txt_manual.setValidator(validator)
        self.txt_manual.setStyleSheet(f"""
            QLineEdit {{
                background-color: {tok.bg_canvas};
                border: 1px solid {tok.border_default};
                border-radius: 4px;
                color: {tok.border_focus};
                font-weight: bold;
                padding: 6px 10px;
            }}
            QLineEdit:focus {{
                border-color: {tok.border_focus};
            }}
        """)
        self.txt_manual.textChanged.connect(self._check_conflict)
        self.txt_manual.setVisible(False)
        s_lay.addWidget(self.txt_manual)

        self.lbl_warning = QLabel("", sel_frame)
        self.lbl_warning.setStyleSheet(f"color: {tok.semantic_warning}; font-size: 11px;")
        self.lbl_warning.setWordWrap(True)
        self.lbl_warning.setVisible(False)
        s_lay.addWidget(self.lbl_warning)

        root.addWidget(sel_frame)

        # Selección inicial
        if self.current_source and self.current_source != self.target_code:
            idx = self.cbo_sources.findData(self.current_source)
            if idx != -1:
                self.cbo_sources.setCurrentIndex(idx)
            else:
                self.cbo_sources.setCurrentIndex(self.cbo_sources.findData("__MANUAL__"))
                self.txt_manual.setText(self.current_source)
        else:
            self.cbo_sources.setCurrentIndex(0)

        # 3. Personalización del Footer
        self.footer_layout.setContentsMargins(0, 10, 0, 0)
        self.btn_accept.setText("Aplicar")
        self.btn_accept.setIcon(IconProvider.get_icon(AppIcon.ACTION_SAVE, color="#FFFFFF"))

        self.btn_reset_native = QPushButton("Restablecer a Nativo", self)
        self.btn_reset_native.clicked.connect(self._on_reset_to_native)
        self.footer_layout.insertWidget(0, self.btn_reset_native)

    def _on_source_combo_changed(self):
        data = self.cbo_sources.currentData()
        is_manual = (data == "__MANUAL__")
        self.txt_manual.setVisible(is_manual)
        if is_manual:
            self.txt_manual.setFocus()
        self._check_conflict()

    def _check_conflict(self):
        data = self.cbo_sources.currentData()
        code = self.txt_manual.text().strip().zfill(4) if data == "__MANUAL__" else data

        if not code or code in ("__NATIVE__", "__MANUAL__"):
            self.lbl_warning.setVisible(False)
            return

        if code == self.target_code:
            self.lbl_warning.setText(f"Información: El canal {code} es idéntico al destino. Se registrará como canal nativo.")
            self.lbl_warning.setVisible(True)
        elif code in self.existing_tab_sources:
            self.lbl_warning.setText(f"Advertencia: El canal físico {code} ya se encuentra asignado a otra curva en esta pestaña.")
            self.lbl_warning.setVisible(True)
        else:
            self.lbl_warning.setVisible(False)

    def _on_reset_to_native(self):
        self.selected_source_result = ""
        super().accept()

    def accept(self):
        data = self.cbo_sources.currentData()

        if data == "__NATIVE__":
            self.selected_source_result = ""
            super().accept()
            return

        if data == "__MANUAL__":
            code = self.txt_manual.text().strip()
            if len(code) != 4 or not code.isdigit():
                QMessageBox.warning(self, "Validación", "El código físico WITS0 debe contener exactamente 4 dígitos numéricos.")
                return
            chosen = code.zfill(4)
        else:
            chosen = str(data).strip().zfill(4)

        if chosen == self.target_code:
            self.selected_source_result = ""
        else:
            self.selected_source_result = chosen

        super().accept()

    def get_selected_source(self) -> str:
        """Retorna el código físico seleccionado o cadena vacía si es nativo."""
        return self.selected_source_result if self.selected_source_result is not None else ""

    def get_selected_source_raw(self) -> str:
        """Alias para máxima compatibilidad."""
        return self.get_selected_source()