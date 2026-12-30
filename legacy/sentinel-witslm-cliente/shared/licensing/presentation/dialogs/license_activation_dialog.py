"""
shared/licensing/presentation/dialogs/license_activation_dialog.py
Diálogo modal institucional para visualización, consulta y activación de licencias digitales.
Conforme al sistema de diseño Industrial Slate y la Arquitectura Hexagonal (cero emojis).
"""
from typing import Optional, Dict
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QFrame, QGridLayout, QFileDialog, QMessageBox,
    QApplication
)
from PySide6.QtCore import Qt

from ui.styles.icons import AppIcon
from ui.styles.icon_provider import IconProvider
from ui.styles.theme_manager import ThemeManager
from ui.styles.tokens import ThemeTokens
from shared.presentation.dialogs.base_dialog import BaseIndustrialDialog
from shared.presentation.widgets.hmi_status_badge import HmiStatusBadge, BadgeSeverity
from shared.licensing.application.license_service import LicenseService
from shared.licensing.domain.models import LicenseStatus, SystemModule


class LicenseActivationDialog(BaseIndustrialDialog):
    """Diálogo modal para gestión del ciclo de vida y activación de licencias."""

    def __init__(self, license_service: LicenseService, parent: Optional[QWidget] = None):
        self.license_service = license_service
        self._module_indicators: Dict[str, QLabel] = {}
        super().__init__(
            title="Administración y Activación de Licencia",
            subtitle="Consulta de identificador de instalación y carga de certificados de producto.",
            parent=parent,
            icon_ref=AppIcon.LOCK_LOCKED
        )
        self.setMinimumWidth(560)
        self._setup_dialog_content(self.content_layout)
        self.btn_accept.setVisible(False)
        self.btn_cancel.setVisible(False)
        self._refresh_license_display()

    def _setup_dialog_content(self, container_layout: QVBoxLayout):
        tokens = self._tokens

        # 1. Franja Superior de Estado de Licencia
        status_box = QFrame()
        status_box.setObjectName("license_status_frame")
        status_lay = QHBoxLayout(status_box)
        status_lay.setContentsMargins(12, 10, 12, 10)
        status_lay.setSpacing(10)

        self.lbl_status_desc = QLabel("Estado del Sistema:")
        self.lbl_status_desc.setStyleSheet(f"color: {tokens.text_secondary}; font-weight: bold;")
        status_lay.addWidget(self.lbl_status_desc)

        self.badge_license_status = HmiStatusBadge(
            text="CONSULTANDO...",
            severity=BadgeSeverity.INFO,
            icon_ref=AppIcon.LOCK_LOCKED
        )
        status_lay.addWidget(self.badge_license_status)
        status_lay.addStretch()

        container_layout.addWidget(status_box)

        # 2. Identificador de Instalación (Machine Key)
        lbl_inst_title = QLabel("IDENTIFICADOR DE INSTALACIÓN:")
        lbl_inst_title.setStyleSheet(f"color: {tokens.text_disabled}; font-size: 10px; font-weight: bold; letter-spacing: 0.5px;")
        container_layout.addWidget(lbl_inst_title)

        hw_box = QFrame()
        hw_lay = QHBoxLayout(hw_box)
        hw_lay.setContentsMargins(0, 0, 0, 0)
        hw_lay.setSpacing(8)

        self.txt_installation_id = QLineEdit(self.license_service.installation_id)
        self.txt_installation_id.setReadOnly(True)
        self.txt_installation_id.setToolTip("Comparta este identificador con el emisor para generar su licencia comercial.")
        hw_lay.addWidget(self.txt_installation_id)

        self.btn_copy_id = QPushButton(" Copiar")
        self.btn_copy_id.setIcon(IconProvider.get_icon(AppIcon.ACTION_DUPLICATE, color=tokens.text_primary))
        self.btn_copy_id.clicked.connect(self._copy_installation_id)
        hw_lay.addWidget(self.btn_copy_id)

        container_layout.addWidget(hw_box)

        # 3. Datos del Certificado Activo
        lbl_details_title = QLabel("DETALLES DEL TITULAR Y VIGENCIA:")
        lbl_details_title.setStyleSheet(f"color: {tokens.text_disabled}; font-size: 10px; font-weight: bold; letter-spacing: 0.5px;")
        container_layout.addWidget(lbl_details_title)

        details_frame = QFrame()
        details_frame.setObjectName("details_frame")
        details_frame.setStyleSheet(f"""
            QFrame#details_frame {{
                background-color: {tokens.bg_surface};
                border: 1px solid {tokens.border_default};
                border-radius: 4px;
                padding: 10px;
            }}
        """)
        d_lay = QGridLayout(details_frame)
        d_lay.setContentsMargins(10, 10, 10, 10)
        d_lay.setSpacing(8)

        d_lay.addWidget(QLabel("Titular / Cliente:"), 0, 0)
        self.lbl_customer = QLabel("--")
        self.lbl_customer.setStyleSheet(f"color: {tokens.text_primary}; font-weight: bold;")
        d_lay.addWidget(self.lbl_customer, 0, 1)

        d_lay.addWidget(QLabel("ID de Licencia:"), 1, 0)
        self.lbl_lic_id = QLabel("--")
        self.lbl_lic_id.setStyleSheet(f"color: {tokens.text_primary}; font-family: monospace;")
        d_lay.addWidget(self.lbl_lic_id, 1, 1)

        d_lay.addWidget(QLabel("Vigencia (Lease):"), 2, 0)
        self.lbl_lease_until = QLabel("--")
        self.lbl_lease_until.setStyleSheet(f"color: {tokens.text_primary};")
        d_lay.addWidget(self.lbl_lease_until, 2, 1)

        container_layout.addWidget(details_frame)

        # 4. Catálogo de Módulos Autorizados
        lbl_modules_title = QLabel("MÓDULOS DE SISTEMA AUTORIZADOS:")
        lbl_modules_title.setStyleSheet(f"color: {tokens.text_disabled}; font-size: 10px; font-weight: bold; letter-spacing: 0.5px;")
        container_layout.addWidget(lbl_modules_title)

        modules_frame = QFrame()
        modules_frame.setObjectName("modules_frame")
        modules_frame.setStyleSheet(f"""
            QFrame#modules_frame {{
                background-color: {tokens.bg_surface};
                border: 1px solid {tokens.border_default};
                border-radius: 4px;
                padding: 10px;
            }}
        """)
        m_lay = QGridLayout(modules_frame)
        m_lay.setContentsMargins(10, 10, 10, 10)
        m_lay.setHorizontalSpacing(16)
        m_lay.setVerticalSpacing(8)

        catalog_labels = [
            (SystemModule.CORE.value, "Núcleo WITS0 y Envío Primario", 0, 0),
            (SystemModule.SERIAL.value, "Ingesta Serial RS-232 / USB", 1, 0),
            (SystemModule.MULTI_SERVER.value, "Transmisión Multi-Servidor Paralela", 2, 0),
            (SystemModule.TRAJECTORY.value, "Objeto Trajectory y Lector Excel", 3, 0),
            (SystemModule.REPORTING.value, "Exportación y Auditoría SOAP", 0, 1),
            (SystemModule.UOM_CONVERSION.value, "Conversión Dimensional Matemática", 1, 1),
            (SystemModule.ADVANCED_ROUTING.value, "Re-enrutamiento Físico Dinámico", 2, 1),
        ]

        for mod_key, label_text, row, col in catalog_labels:
            h_row = QHBoxLayout()
            h_row.setSpacing(6)
            ind = QLabel()
            lbl = QLabel(label_text)
            lbl.setStyleSheet(f"color: {tokens.text_secondary}; font-size: 11px;")
            h_row.addWidget(ind)
            h_row.addWidget(lbl)
            h_row.addStretch()

            self._module_indicators[mod_key] = ind
            m_lay.addLayout(h_row, row, col)

        container_layout.addWidget(modules_frame)

        # 5. Barra Inferior de Acciones
        actions_lay = QHBoxLayout()
        actions_lay.setContentsMargins(0, 8, 0, 0)
        actions_lay.setSpacing(10)

        self.btn_import_lic = QPushButton(" Cargar Certificado (*.lic)...")
        self.btn_import_lic.setIcon(IconProvider.get_icon(AppIcon.ACTION_IMPORT, color="#FFFFFF"))
        self.btn_import_lic.setStyleSheet(f"""
            QPushButton {{
                background-color: {tokens.accent_primary};
                color: #FFFFFF;
                font-weight: bold;
                padding: 7px 16px;
                border-radius: 4px;
            }}
            QPushButton:hover {{
                background-color: {tokens.accent_hover};
            }}
        """)
        self.btn_import_lic.clicked.connect(self._import_license_file)
        actions_lay.addWidget(self.btn_import_lic)

        actions_lay.addStretch()

        self.btn_close = QPushButton(" Cerrar")
        self.btn_close.setIcon(IconProvider.get_icon(AppIcon.STATE_ERROR, color=tokens.text_primary))
        self.btn_close.clicked.connect(self.accept)
        actions_lay.addWidget(self.btn_close)

        container_layout.addLayout(actions_lay)

    def _copy_installation_id(self):
        QApplication.clipboard().setText(self.txt_installation_id.text())
        QMessageBox.information(
            self,
            "Identificador Copiado",
            "El identificador de instalación fue copiado al portapapeles.\n"
            "Envíelo a soporte técnico para emitir su certificado de activación."
        )

    def _import_license_file(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Seleccionar Archivo de Licencia",
            "",
            "Archivos de Licencia (*.lic *.json);;Todos los archivos (*.*)"
        )
        if not file_path:
            return

        ok, msg = self.license_service.load_license_from_file(file_path)
        self._refresh_license_display()

        if ok:
            if self.license_service.is_dev_mode:
                QMessageBox.information(
                    self,
                    "Modo Desarrollo Activo",
                    "El bypass de licencia está activo; no se requiere una firma "
                    f"comercial para esta ejecución.<br><br><b>Detalle:</b> {msg}"
                )
            else:
                QMessageBox.information(
                    self,
                    "Activación Exitosa",
                    f"La licencia comercial se verificó y activó correctamente.<br><br><b>Detalle:</b> {msg}"
                )
        else:
            QMessageBox.critical(
                self,
                "Fallo de Activación",
                f"No fue posible activar la licencia seleccionada:<br><br>{msg}"
            )

    def _refresh_license_display(self):
        tokens = self._tokens
        cert = self.license_service.active_certificate

        if self.license_service.is_dev_mode:
            self.badge_license_status.set_status("MODO DESARROLLO (BYPASS)", BadgeSeverity.WARNING, AppIcon.TOOLS_MENU)
            self.lbl_customer.setText("Laboratorio Interno (Ingeniería)")
            self.lbl_lic_id.setText("LIC-DEV-BYPASS")
            self.lbl_lease_until.setText("Indefinida (Modo Desarrollo Activo)")
        elif cert:
            status = self.license_service.status
            if status == LicenseStatus.ACTIVE:
                self.badge_license_status.set_status("LICENCIA COMERCIAL ACTIVA", BadgeSeverity.SUCCESS, AppIcon.STATE_SUCCESS)
            elif status == LicenseStatus.GRACE_PERIOD:
                rem = self.license_service.remaining_grace_days
                self.badge_license_status.set_status(f"EN GRACIA ({rem} DÍAS)", BadgeSeverity.WARNING, AppIcon.STATE_WARNING)
            else:
                self.badge_license_status.set_status("LICENCIA EXPIRADA", BadgeSeverity.ERROR, AppIcon.STATE_ERROR)

            self.lbl_customer.setText(cert.customer)
            self.lbl_lic_id.setText(cert.lic_id)
            self.lbl_lease_until.setText(f"{cert.lease_until} (Gracia: {cert.offline_grace_days} días)")
        else:
            self.badge_license_status.set_status("MODO COMUNITARIO", BadgeSeverity.INFO, AppIcon.LOCK_LOCKED)
            self.lbl_customer.setText("Sin Licencia Comercial Cargada")
            self.lbl_lic_id.setText("--")
            self.lbl_lease_until.setText("Ilimitada (Solo funciones base)")

        self.badge_license_status.setToolTip(self.license_service.status_message)
        if not self.license_service.is_dev_mode and not self.license_service.public_key_configured:
            detail = self.license_service.public_key_error
            self.btn_import_lic.setToolTip(
                detail
                or (
                    "Configure SENTINEL_LICENSE_PUBLIC_KEY o "
                    "SENTINEL_LICENSE_PUBLIC_KEY_FILE con la clave pública Ed25519 del emisor."
                )
            )

        for mod_key, ind_lbl in self._module_indicators.items():
            active = self.license_service.is_module_active(mod_key)
            if active:
                ind_lbl.setPixmap(IconProvider.get_icon(AppIcon.STATUS_OK, color=tokens.semantic_success).pixmap(14, 14))
                ind_lbl.setToolTip(f"Módulo '{mod_key}' activo y autorizado.")
            else:
                ind_lbl.setPixmap(IconProvider.get_icon(AppIcon.LOCK_LOCKED, color=tokens.text_disabled).pixmap(14, 14))
                ind_lbl.setToolTip(f"Módulo '{mod_key}' restringido: requiere licencia comercial.")