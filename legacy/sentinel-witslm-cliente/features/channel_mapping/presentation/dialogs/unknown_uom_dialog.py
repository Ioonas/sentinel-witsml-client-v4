"""
features/channel_mapping/presentation/dialogs/unknown_uom_dialog.py
Diálogo modal asistido para resolver unidades de medida desconocidas o fuera de catálogo.
Alineado con el sistema de diseño Industrial Slate y la Arquitectura Hexagonal.
"""
from typing import Optional, List
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QComboBox,
    QLineEdit, QPushButton, QRadioButton, QButtonGroup, QFrame
)
from PySide6.QtCore import Qt

from ui.styles.icons import AppIcon
from ui.styles.icon_provider import IconProvider
from shared.presentation.dialogs.base_dialog import BaseIndustrialDialog
from shared.domain.uom import (
    PHYSICAL_DIMENSIONS, WITSML_UOMS, register_custom_uom_alias
)


class UnknownUomDialog(BaseIndustrialDialog):
    """Diálogo modal para clasificar y resolver unidades no estándar sin bloquear la operación."""

    def __init__(
        self,
        raw_uom: str,
        channel_mnemonic: str = "",
        parent: Optional[QWidget] = None
    ):
        self.raw_uom = raw_uom.strip()
        self.channel_mnemonic = channel_mnemonic
        self._resolved_uom = self.raw_uom

        super().__init__(
            title="Resolución de Unidad No Catalogada",
            icon_ref=AppIcon.STATE_WARNING,
            subtitle=f"La unidad '{self.raw_uom}' no está registrada en el estándar Energistics WITSML.",
            parent=parent
        )
        self.resize(520, 360)
        self._setup_content()

    def _setup_content(self):
        lay = self.content_layout
        tok = self._tokens

        # Panel explicativo informativo
        info_frame = QFrame()
        info_frame.setStyleSheet(f"""
            QFrame {{
                background-color: {tok.bg_canvas};
                border: 1px solid {tok.border_subtle};
                border-radius: 6px;
                padding: 8px;
            }}
        """)
        info_layout = QVBoxLayout(info_frame)
        info_layout.setContentsMargins(8, 8, 8, 8)
        info_layout.setSpacing(4)

        lbl_desc = QLabel(
            f"Curva: <b>{self.channel_mnemonic or 'Canal'}</b> — Unidad ingresada: <b>{self.raw_uom}</b><br>"
            "Seleccione cómo desea que el sistema gestione esta magnitud física para "
            "garantizar conversiones precisas y compatibilidad de transmisión."
        )
        lbl_desc.setWordWrap(True)
        lbl_desc.setStyleSheet(f"color: {tok.text_primary}; font-size: 11px;")
        info_layout.addWidget(lbl_desc)
        lay.addWidget(info_frame)

        # Opciones de resolución
        self.bg_options = QButtonGroup(self)

        self.rb_custom = QRadioButton("Aceptar como Unidad de Campo Libre / Operativa")
        self.rb_custom.setStyleSheet(f"color: {tok.text_primary}; font-weight: bold;")
        self.rb_custom.setChecked(True)
        self.bg_options.addButton(self.rb_custom, 0)
        lay.addWidget(self.rb_custom)

        lbl_custom_hint = QLabel(
            "Se conserva la etiqueta textual exacta ingresada. No se aplicarán conversiones automáticas."
        )
        lbl_custom_hint.setStyleSheet(f"color: {tok.text_secondary}; font-size: 11px; margin-left: 20px;")
        lay.addWidget(lbl_custom_hint)

        self.rb_dimension = QRadioButton("Asociar a una Magnitud Física y Normalizar")
        self.rb_dimension.setStyleSheet(f"color: {tok.text_primary}; font-weight: bold;")
        self.bg_options.addButton(self.rb_dimension, 1)
        lay.addWidget(self.rb_dimension)

        # Contenedor de selección dimensional asistida
        self.dim_container = QWidget()
        dim_layout = QVBoxLayout(self.dim_container)
        dim_layout.setContentsMargins(20, 4, 4, 4)
        dim_layout.setSpacing(8)

        # Selector de Dimensión
        row_dim = QHBoxLayout()
        row_dim.addWidget(QLabel("Magnitud / Familia Física:"))
        self.cbo_dimension = QComboBox()
        self.cbo_dimension.addItems(sorted(list(PHYSICAL_DIMENSIONS.keys())))
        self.cbo_dimension.currentTextChanged.connect(self._on_dimension_changed)
        row_dim.addWidget(self.cbo_dimension, 1)
        dim_layout.addLayout(row_dim)

        # Selector de Unidad Canónica dentro de la dimensión
        row_target = QHBoxLayout()
        row_target.addWidget(QLabel("Unidad Canónica WITSML:"))
        self.cbo_canonical = QComboBox()
        row_target.addWidget(self.cbo_canonical, 1)
        dim_layout.addLayout(row_target)

        lay.addWidget(self.dim_container)

        self.rb_custom.toggled.connect(self._update_ui_state)
        self.rb_dimension.toggled.connect(self._update_ui_state)

        self._on_dimension_changed(self.cbo_dimension.currentText())
        self._update_ui_state()

        # Configuración del botón de aceptación en footer
        self.btn_accept.setText("Confirmar Resolución")
        self.btn_accept.setIcon(IconProvider.get_icon(AppIcon.CHECK, color="#FFFFFF"))
        self.btn_accept.clicked.connect(self._on_accept)

    def _update_ui_state(self):
        enabled = self.rb_dimension.isChecked()
        self.dim_container.setEnabled(enabled)

    def _on_dimension_changed(self, dimension_name: str):
        self.cbo_canonical.clear()
        canonical_units: List[str] = [
            k for k, v in WITSML_UOMS.items()
            if isinstance(v, dict) and v.get("dimension") == dimension_name
        ]
        if not canonical_units:
            meta = PHYSICAL_DIMENSIONS.get(dimension_name, {})
            canonical_units = meta.get("units", [])
        self.cbo_canonical.addItems(sorted(canonical_units))

    def _on_accept(self):
        if self.rb_dimension.isChecked():
            canonical = self.cbo_canonical.currentText().strip()
            if canonical:
                self._resolved_uom = canonical
                register_custom_uom_alias(self.raw_uom, canonical)
        else:
            self._resolved_uom = self.raw_uom

        self.accept()

    def get_resolved_uom(self) -> str:
        return self._resolved_uom