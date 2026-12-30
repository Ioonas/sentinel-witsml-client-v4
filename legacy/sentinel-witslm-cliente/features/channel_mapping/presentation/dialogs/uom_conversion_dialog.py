"""
features/channel_mapping/presentation/dialogs/uom_conversion_dialog.py
Diálogo modal asistido de conversión dimensional estandarizado sobre BaseIndustrialDialog.
Alineado estrictamente con el motor de dominio shared.domain.uom y el sistema Industrial Slate.
"""
from typing import Optional, Dict, Any, List
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel,
    QComboBox, QLineEdit, QGroupBox, QListView
)
from PySide6.QtCore import Qt

from ui.styles.icons import AppIcon
from ui.styles.tokens import ThemeTokens
from shared.presentation.dialogs.base_dialog import BaseIndustrialDialog
from shared.domain.uom import (
    WITSML_UOMS, convert_value, validate_uom, PHYSICAL_DIMENSIONS
)


class UomConversionDialog(BaseIndustrialDialog):
    """Diálogo modal para configurar la conversión dimensional y factores de escala."""

    def __init__(
        self,
        base_uom: str = "unitless",
        current_uom: Optional[str] = None,
        target_uom: Optional[str] = None,
        mnemonic: str = "",
        channel_mnemonic: Optional[str] = None,
        parent: Optional[QWidget] = None,
        **kwargs
    ):
        raw_base = (base_uom or kwargs.get("source_uom", "unitless")).strip()
        _, self.base_uom = validate_uom(raw_base)
        self.target_uom = (target_uom or current_uom or self.base_uom).strip()
        self.mnemonic = mnemonic or channel_mnemonic or kwargs.get("channel_mnemonic", "Canal")

        self.dim_name, self.base_si, self.dim_desc = self._detect_dimension_details(self.base_uom)

        super().__init__(
            title=f"Conversión de Unidad — {self.mnemonic}",
            icon_ref=AppIcon.SETTINGS,
            subtitle=f"Unidad base del sensor: '{self.base_uom}' | Magnitud: {self.dim_name}",
            parent=parent
        )
        self.resize(560, 460)

        self._setup_content()
        self._update_conversion_preview()
        self._apply_dialog_theme(self.theme_manager.tokens)

    def _detect_dimension_details(self, uom: str) -> tuple:
        """Determina la magnitud física, la unidad base SI y la descripción técnica desde el dominio."""
        meta = WITSML_UOMS.get(uom, {})
        base_si = meta.get("base", "unitless")

        for dim_title, dim_info in PHYSICAL_DIMENSIONS.items():
            if dim_info.get("base") == base_si:
                return dim_title, base_si, dim_info.get("desc", "")

        return "Adimensional / General", base_si, "Magnitud sin escala dimensional específica."

    def _setup_content(self):
        """Construye las tres tarjetas ergonómicas de configuración y validación."""
        lay = self.content_layout
        lay.setSpacing(10)

        # ---------------------------------------------------------------------
        # 1. Tarjeta: Propiedades de la Magnitud Física
        # ---------------------------------------------------------------------
        self.grp_dim = QGroupBox("Propiedades de la Magnitud Física")
        lay_dim = QGridLayout(self.grp_dim)
        lay_dim.setSpacing(8)
        lay_dim.setContentsMargins(12, 12, 12, 12)

        lay_dim.addWidget(QLabel("Magnitud / Familia:"), 0, 0)
        self.lbl_dim_title = QLabel(f"<b>{self.dim_name}</b>")
        lay_dim.addWidget(self.lbl_dim_title, 0, 1)

        lay_dim.addWidget(QLabel("Unidad Base SI:"), 0, 2)
        self.lbl_base_si = QLabel(f"<code>{self.base_si}</code>")
        lay_dim.addWidget(self.lbl_base_si, 0, 3)

        lay_dim.addWidget(QLabel("Unidad Sensor:"), 1, 0)
        uom_info = WITSML_UOMS.get(self.base_uom, {})
        uom_desc = uom_info.get("name", self.base_uom)
        self.lbl_sensor_uom = QLabel(f"<b>{self.base_uom}</b> ({uom_desc})")
        lay_dim.addWidget(self.lbl_sensor_uom, 1, 1, 1, 3)

        self.lbl_dim_desc = QLabel(self.dim_desc)
        self.lbl_dim_desc.setWordWrap(True)
        lay_dim.addWidget(self.lbl_dim_desc, 2, 0, 1, 4)

        lay.addWidget(self.grp_dim)

        # ---------------------------------------------------------------------
        # 2. Tarjeta: Transformación de Salida WITSML
        # ---------------------------------------------------------------------
        self.grp_sel = QGroupBox("Transformación de Salida WITSML")
        lay_sel = QVBoxLayout(self.grp_sel)
        lay_sel.setSpacing(8)
        lay_sel.setContentsMargins(12, 12, 12, 12)

        h_sel = QHBoxLayout()
        h_sel.addWidget(QLabel("Unidad Destino (Transmitida):"))
        self.cbo_target = QComboBox()
        self.cbo_target.setMinimumWidth(280)
        # Vista QListView para garantizar la aplicación estricta de QSS sin bordes blancos nativos
        self.cbo_target.setView(QListView())

        # Poblar unidades compatibles con la misma base SI
        compatible_uoms: List[str] = [
            k for k, v in WITSML_UOMS.items()
            if isinstance(v, dict) and v.get("base") == self.base_si
        ]
        if not compatible_uoms or self.base_si == "unitless":
            compatible_uoms = sorted(list(WITSML_UOMS.keys()))

        for u_code in compatible_uoms:
            desc = WITSML_UOMS.get(u_code, {}).get("name", u_code)
            self.cbo_target.addItem(f"{u_code} — {desc}", u_code)

        idx = self.cbo_target.findData(self.target_uom)
        if idx >= 0:
            self.cbo_target.setCurrentIndex(idx)
        else:
            idx_b = self.cbo_target.findData(self.base_uom)
            if idx_b >= 0:
                self.cbo_target.setCurrentIndex(idx_b)

        self.cbo_target.currentIndexChanged.connect(self._update_conversion_preview)
        h_sel.addWidget(self.cbo_target, 1)
        lay_sel.addLayout(h_sel)

        self.lbl_factor = QLabel()
        lay_sel.addWidget(self.lbl_factor)

        lay.addWidget(self.grp_sel)

        # ---------------------------------------------------------------------
        # 3. Tarjeta: Calculadora de Ensayo en Vivo & Precedencia
        # ---------------------------------------------------------------------
        self.grp_calc = QGroupBox("Calculadora de Ensayo en Vivo & Precedencia")
        lay_calc = QGridLayout(self.grp_calc)
        lay_calc.setSpacing(8)
        lay_calc.setContentsMargins(12, 12, 12, 12)

        lay_calc.addWidget(QLabel("Valor de Entrada:"), 0, 0)
        self.txt_test_val = QLineEdit("100.0")
        self.txt_test_val.setFixedWidth(110)
        self.txt_test_val.textChanged.connect(self._update_conversion_preview)
        lay_calc.addWidget(self.txt_test_val, 0, 1)

        self.lbl_unit_in = QLabel(self.base_uom)
        lay_calc.addWidget(self.lbl_unit_in, 0, 2)

        lay_calc.addWidget(QLabel("Valor Convertido:"), 0, 3)
        self.lbl_calc_out = QLabel("---")
        lay_calc.addWidget(self.lbl_calc_out, 0, 4)

        self.lbl_formula = QLabel(
            "Regla de cálculo: <b>V<sub>final</sub> = convert(V<sub>raw</sub> + Offset)</b><br>"
            "<span style='font-size:10px;'>El offset aritmético se suma a la lectura nativa del sensor antes de aplicar la conversión.</span>"
        )
        self.lbl_formula.setWordWrap(True)
        lay_calc.addWidget(self.lbl_formula, 1, 0, 1, 5)

        lay.addWidget(self.grp_calc)

    def _update_conversion_preview(self):
        """Calcula el factor de escala y actualiza el probador interactivo en tiempo real."""
        if not hasattr(self, 'cbo_target') or not hasattr(self, 'txt_test_val'):
            return

        target = self.get_selected_uom()
        tokens = self.theme_manager.tokens

        # 1. Cálculo del factor unitario directo
        sample_1 = convert_value(1.0, self.base_uom, target)
        if sample_1 is not None and abs(sample_1) > 1e-12:
            self.lbl_factor.setText(f"Relación de conversión: 1 {self.base_uom} = {sample_1:.6g} {target}")
            self.lbl_factor.setStyleSheet(f"color: {tokens.semantic_success}; font-weight: bold; font-size: 11px;")
            if hasattr(self, 'btn_accept'):
                self.btn_accept.setEnabled(True)
        else:
            self.lbl_factor.setText("Unidades incompatibles o sin factor afín.")
            self.lbl_factor.setStyleSheet(f"color: {tokens.semantic_error}; font-weight: bold; font-size: 11px;")
            if hasattr(self, 'btn_accept'):
                self.btn_accept.setEnabled(False)

        # 2. Calculadora de prueba interactiva
        raw_txt = self.txt_test_val.text().strip()
        try:
            val_in = float(raw_txt)
            res_val = convert_value(val_in, self.base_uom, target)
            if res_val is not None:
                self.lbl_calc_out.setText(f"{res_val:.4f} {target}")
                self.lbl_calc_out.setStyleSheet(f"color: {tokens.border_focus}; font-weight: bold; font-size: 13px;")
            else:
                self.lbl_calc_out.setText("N/A")
                self.lbl_calc_out.setStyleSheet(f"color: {tokens.semantic_error}; font-weight: bold; font-size: 13px;")
        except ValueError:
            self.lbl_calc_out.setText("Valor Inválido")
            self.lbl_calc_out.setStyleSheet(f"color: {tokens.semantic_warning}; font-size: 11px;")

    def get_selected_uom(self) -> str:
        """Retorna el código limpio de la unidad de salida seleccionada."""
        if hasattr(self, 'cbo_target'):
            data = self.cbo_target.currentData()
            if data:
                return str(data)
            txt = self.cbo_target.currentText().split("—")[0].strip()
            return txt or self.base_uom
        return self.base_uom

    def get_conversion_result(self) -> Dict[str, Any]:
        """Retorna el payload de conversión esperado por MappingsPanel."""
        target = self.get_selected_uom()
        factor = convert_value(1.0, self.base_uom, target) or 1.0
        return {
            "base_uom": self.base_uom,
            "target_uom": target,
            "factor": factor,
            "is_converted": (target != self.base_uom),
            "is_manual": True,
            "mnemonic": self.mnemonic
        }

    def _apply_dialog_theme(self, tokens: Optional[ThemeTokens] = None, *args, **kwargs):
        """Aplica la jerarquía cromática de Industrial Slate a todos los controles."""
        tok = tokens or getattr(self, "_tokens", None) or self.theme_manager.tokens
        super()._apply_dialog_theme(tok)

        box_style = f"""
            QGroupBox {{
                background-color: {tok.bg_surface};
                border: 1px solid {tok.border_default};
                border-radius: 6px;
                margin-top: 10px;
                font-weight: bold;
                color: {tok.text_primary};
            }}
            QGroupBox::title {{
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 4px;
            }}
        """

        if hasattr(self, 'grp_dim'):
            self.grp_dim.setStyleSheet(box_style)
            self.grp_sel.setStyleSheet(box_style)
            self.grp_calc.setStyleSheet(box_style)

            self.lbl_dim_title.setStyleSheet(f"color: {tok.border_focus};")
            self.lbl_base_si.setStyleSheet(f"color: {tok.text_secondary};")
            self.lbl_sensor_uom.setStyleSheet(f"color: {tok.semantic_info};")
            self.lbl_dim_desc.setStyleSheet(f"color: {tok.text_secondary}; font-size: 11px;")

            self.lbl_unit_in.setStyleSheet(f"color: {tok.text_secondary}; font-weight: bold;")
            self.lbl_formula.setStyleSheet(f"color: {tok.text_secondary}; font-size: 11px;")

            self._update_conversion_preview()