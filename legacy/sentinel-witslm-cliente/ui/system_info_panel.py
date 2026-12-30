"""
ui/system_info_panel.py
Pestaña informativa de versión instalada, licencia y entorno de ejecución.
"""
from __future__ import annotations

from typing import Dict, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QApplication, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QPushButton, QScrollArea, QVBoxLayout, QWidget
)

from shared.app_metadata import get_runtime_metadata
from shared.licensing.domain.models import (
    LicenseStatus, MODULE_LABELS, SystemModule
)
from shared.presentation.dialogs.context_help_dialog import (
    ContextHelpDialog, HelpSection
)
from shared.presentation.widgets.context_help_button import ContextHelpButton
from shared.presentation.widgets.hmi_status_badge import BadgeSeverity, HmiStatusBadge
from shared.presentation.widgets.industrial_card import IndustrialCard
from ui.styles.icon_provider import IconProvider
from ui.styles.icons import AppIcon
from ui.styles.theme_manager import ThemeManager
from ui.styles.tokens import ThemeTokens


class SystemInfoPanel(QWidget):
    """Resumen de la instalación actual y del estado de la licencia."""

    license_dialog_requested = Signal()

    def __init__(self, license_service=None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.license_service = license_service
        self._theme_manager = ThemeManager()
        self._tokens: ThemeTokens = self._theme_manager.tokens
        self._field_labels: list[QLabel] = []
        self._value_labels: Dict[str, QLabel] = {}
        self._module_indicators: Dict[str, QLabel] = {}

        self._setup_ui()
        self._apply_theme(self._tokens)
        self._theme_manager.theme_changed.connect(self._apply_theme)
        self.refresh()

    # -------------------------------------------------------------------------
    # Construcción de interfaz
    # -------------------------------------------------------------------------
    def _setup_ui(self) -> None:
        self._root_layout = QVBoxLayout(self)
        self._root_layout.setContentsMargins(10, 8, 10, 8)
        self._root_layout.setSpacing(8)

        self._header_layout = QHBoxLayout()
        self._header_layout.setContentsMargins(0, 0, 0, 0)
        self._header_layout.setSpacing(8)

        title_layout = QVBoxLayout()
        title_layout.setContentsMargins(0, 0, 0, 0)
        title_layout.setSpacing(1)
        self.lbl_title = QLabel("Información del Sistema")
        title_layout.addWidget(self.lbl_title)
        self.lbl_subtitle = QLabel(
            "Versión instalada, licencia, módulos habilitados y entorno de ejecución."
        )
        title_layout.addWidget(self.lbl_subtitle)
        self._header_layout.addLayout(title_layout, 1)

        self.btn_help = ContextHelpButton("Mostrar ayuda sobre información del sistema")
        self.btn_help.clicked.connect(self.show_context_help)
        self._header_layout.addWidget(self.btn_help)

        self.btn_refresh = QPushButton(" Actualizar")
        self.btn_refresh.clicked.connect(self.refresh)
        self._header_layout.addWidget(self.btn_refresh)

        self.btn_license = QPushButton(" Licencia...")
        self.btn_license.clicked.connect(self.license_dialog_requested.emit)
        self._header_layout.addWidget(self.btn_license)

        self._root_layout.addLayout(self._header_layout)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        content = QWidget()
        self._content_layout = QVBoxLayout(content)
        self._content_layout.setContentsMargins(0, 0, 6, 0)
        self._content_layout.setSpacing(8)

        self.summary_card = IndustrialCard(
            "Estado general", AppIcon.NAV_SYSTEM_INFO
        )
        summary_row = QHBoxLayout()
        summary_row.setContentsMargins(0, 0, 0, 0)
        summary_row.setSpacing(10)
        self.badge_status = HmiStatusBadge(
            text="CONSULTANDO...",
            severity=BadgeSeverity.INFO,
            icon_ref=AppIcon.INFO,
        )
        summary_row.addWidget(self.badge_status)
        self.lbl_status_message = QLabel("--")
        self.lbl_status_message.setWordWrap(True)
        self.lbl_status_message.setTextFormat(Qt.PlainText)
        summary_row.addWidget(self.lbl_status_message, 1)
        self.summary_card.add_layout(summary_row)

        self.lbl_version_banner = QLabel("--")
        self.lbl_version_banner.setWordWrap(True)
        self.summary_card.add_widget(self.lbl_version_banner)
        self._content_layout.addWidget(self.summary_card)

        self.app_card = IndustrialCard(
            "Aplicación instalada", AppIcon.SYSTEM
        )
        self._app_grid = QGridLayout()
        app_grid = self._app_grid
        app_grid.setContentsMargins(0, 0, 0, 0)
        app_grid.setHorizontalSpacing(14)
        app_grid.setVerticalSpacing(6)
        app_grid.setColumnStretch(1, 1)
        self._add_info_row(app_grid, 0, "Producto:", "app_name")
        self._add_info_row(app_grid, 1, "Versión instalada:", "app_version")
        self._add_info_row(app_grid, 2, "Modo de ejecución:", "app_mode")
        self._add_info_row(app_grid, 3, "Python:", "python_version")
        self._add_info_row(app_grid, 4, "PySide6 / Qt:", "qt_version")
        self._add_info_row(app_grid, 5, "Sistema operativo:", "os_version")
        self._add_info_row(app_grid, 6, "Arquitectura:", "architecture")
        self._add_info_row(app_grid, 7, "Ruta de instalación:", "install_dir")
        self.app_card.add_layout(app_grid)
        self._content_layout.addWidget(self.app_card)

        self.license_card = IndustrialCard(
            "Licencia instalada", AppIcon.LICENSE
        )
        self._license_grid = QGridLayout()
        license_grid = self._license_grid
        license_grid.setContentsMargins(0, 0, 0, 0)
        license_grid.setHorizontalSpacing(14)
        license_grid.setVerticalSpacing(6)
        license_grid.setColumnStretch(1, 1)
        self._add_info_row(license_grid, 0, "Titular / Cliente:", "license_customer")
        self._add_info_row(license_grid, 1, "ID de licencia:", "license_id")
        self._add_info_row(license_grid, 2, "Producto:", "license_product")
        self._add_info_row(license_grid, 3, "Emisor (KID):", "license_kid")
        self._add_info_row(license_grid, 4, "Emitida:", "license_issued")
        self._add_info_row(license_grid, 5, "Vigencia:", "license_lease")
        self._add_info_row(license_grid, 6, "Período de gracia:", "license_grace")
        self._add_info_row(license_grid, 7, "Clave pública del emisor:", "license_public_key")
        self._add_info_row(license_grid, 8, "Archivo de licencia:", "license_path")
        self.license_card.add_layout(license_grid)
        self._content_layout.addWidget(self.license_card)

        self.modules_card = IndustrialCard(
            "Módulos de la licencia", AppIcon.HARDWARE
        )
        self._modules_grid = QGridLayout()
        modules_grid = self._modules_grid
        modules_grid.setContentsMargins(0, 0, 0, 0)
        modules_grid.setHorizontalSpacing(18)
        modules_grid.setVerticalSpacing(6)
        modules_grid.setColumnStretch(1, 1)
        modules_grid.setColumnStretch(3, 1)
        for index, module in enumerate(SystemModule):
            row = index // 2
            col = (index % 2) * 2
            indicator = QLabel()
            indicator.setFixedSize(16, 16)
            modules_grid.addWidget(indicator, row, col)
            label = QLabel(MODULE_LABELS.get(module.value, module.value))
            label.setWordWrap(True)
            modules_grid.addWidget(label, row, col + 1)
            self._module_indicators[module.value] = indicator
            self._field_labels.append(label)
        self.modules_card.add_layout(modules_grid)
        self._content_layout.addWidget(self.modules_card)

        self.support_card = IndustrialCard(
            "Soporte y trazabilidad", AppIcon.INFO
        )
        self._support_grid = QGridLayout()
        support_grid = self._support_grid
        support_grid.setContentsMargins(0, 0, 0, 0)
        support_grid.setHorizontalSpacing(14)
        support_grid.setVerticalSpacing(6)
        support_grid.setColumnStretch(1, 1)

        installation_label = QLabel("Identificador de instalación:")
        installation_label.setWordWrap(True)
        self._field_labels.append(installation_label)
        support_grid.addWidget(installation_label, 0, 0)

        installation_row = QHBoxLayout()
        installation_row.setContentsMargins(0, 0, 0, 0)
        installation_row.setSpacing(6)
        self.txt_installation_id = QLineEdit()
        self.txt_installation_id.setReadOnly(True)
        self.txt_installation_id.setToolTip(
            "Identificador estable de esta instalación para emitir una licencia."
        )
        installation_row.addWidget(self.txt_installation_id, 1)
        self.btn_copy_id = QPushButton(" Copiar")
        self.btn_copy_id.clicked.connect(self._copy_installation_id)
        installation_row.addWidget(self.btn_copy_id)
        support_grid.addLayout(installation_row, 0, 1)

        self._add_info_row(support_grid, 1, "Directorio de trabajo:", "working_dir")
        self.support_card.add_layout(support_grid)
        self._content_layout.addWidget(self.support_card)

        self._content_layout.addStretch(1)
        scroll.setWidget(content)
        self._root_layout.addWidget(scroll, 1)

    def apply_density(self, metrics) -> None:
        self._root_layout.setContentsMargins(
            metrics.layout_margin,
            metrics.layout_margin,
            metrics.layout_margin,
            metrics.layout_margin,
        )
        self._root_layout.setSpacing(metrics.layout_spacing)
        self._header_layout.setSpacing(metrics.layout_spacing)
        self._content_layout.setSpacing(metrics.card_spacing)
        for grid in (
            self._app_grid,
            self._license_grid,
            self._modules_grid,
            self._support_grid,
        ):
            grid.setVerticalSpacing(metrics.card_spacing)
            grid.setHorizontalSpacing(metrics.layout_spacing + 4)
        for card in (
            self.summary_card,
            self.app_card,
            self.license_card,
            self.modules_card,
            self.support_card,
        ):
            apply_density = getattr(card, "apply_density", None)
            if callable(apply_density):
                apply_density(metrics)

    def _add_info_row(
        self,
        grid: QGridLayout,
        row: int,
        label_text: str,
        key: str,
    ) -> QLabel:
        label = QLabel(label_text)
        label.setWordWrap(True)
        value = QLabel("--")
        value.setWordWrap(True)
        value.setTextFormat(Qt.PlainText)
        value.setTextInteractionFlags(Qt.TextSelectableByMouse)
        grid.addWidget(label, row, 0)
        grid.addWidget(value, row, 1)
        self._field_labels.append(label)
        self._value_labels[key] = value
        return value

    # -------------------------------------------------------------------------
    # Actualización de datos
    # -------------------------------------------------------------------------
    def refresh(self) -> None:
        metadata = get_runtime_metadata()
        self._set_value("app_name", metadata["application"])
        self._set_value(
            "app_version",
            f"{metadata['version_label']}  ({metadata['version']})",
        )
        self._set_value("app_mode", metadata["process_mode"])
        self._set_value("python_version", metadata["python"])
        self._set_value(
            "qt_version",
            f"PySide6 {metadata['pyside6']}  /  Qt {metadata['qt']}",
        )
        self._set_value("os_version", metadata["os"])
        self._set_value("architecture", metadata["architecture"])
        self._set_value("install_dir", metadata["install_dir"])
        self._set_value("working_dir", metadata["working_dir"])
        self.lbl_version_banner.setText(
            f"<b>{metadata['application']}</b> — versión instalada "
            f"<b>{metadata['version_label']}</b>. "
            f"Ejecución en {metadata['process_mode'].lower()}."
        )

        self._refresh_license(metadata)
        self._refresh_modules()

    def refresh_license_state(self) -> None:
        """Alias para refrescar la vista tras cargar o retirar una licencia."""
        self.refresh()

    def _refresh_license(self, metadata: Dict[str, str]) -> None:
        service = self.license_service
        if service is None:
            self.badge_status.set_status(
                "SIN SERVICIO DE LICENCIA",
                BadgeSeverity.INFO,
                AppIcon.INFO,
            )
            self.lbl_status_message.setText(
                "El subsistema de licenciamiento no fue inyectado en esta instancia."
            )
            self._clear_license_values()
            return

        cert = service.active_certificate
        status = service.status
        if service.is_dev_mode:
            self.badge_status.set_status(
                "MODO DESARROLLO (BYPASS)",
                BadgeSeverity.WARNING,
                AppIcon.TOOLS_MENU,
            )
        elif status == LicenseStatus.ACTIVE:
            self.badge_status.set_status(
                "LICENCIA COMERCIAL ACTIVA",
                BadgeSeverity.SUCCESS,
                AppIcon.STATE_SUCCESS,
            )
        elif status == LicenseStatus.GRACE_PERIOD:
            self.badge_status.set_status(
                f"EN PERÍODO DE GRACIA ({service.remaining_grace_days} DÍAS)",
                BadgeSeverity.WARNING,
                AppIcon.STATE_WARNING,
            )
        elif status == LicenseStatus.EXPIRED:
            self.badge_status.set_status(
                "LICENCIA EXPIRADA",
                BadgeSeverity.ERROR,
                AppIcon.STATE_ERROR,
            )
        else:
            self.badge_status.set_status(
                "MODO COMUNITARIO",
                BadgeSeverity.INFO,
                AppIcon.LOCK_LOCKED,
            )

        self.lbl_status_message.setText(service.status_message)
        self.badge_status.setToolTip(service.status_message)

        self._set_value("license_customer", cert.customer if cert else "Sin licencia comercial")
        self._set_value("license_id", cert.lic_id if cert else "--")
        self._set_value("license_product", cert.product if cert else "--")
        self._set_value("license_kid", cert.kid if cert else "--")
        self._set_value("license_issued", cert.issued_at if cert else "--")
        self._set_value(
            "license_lease",
            cert.lease_until if cert else "Ilimitada para funciones base",
        )
        self._set_value(
            "license_grace",
            f"{cert.offline_grace_days} días configurados; "
            f"{service.remaining_grace_days} días restantes"
            if cert
            else "No aplica",
        )
        if service.public_key_configured:
            public_key_text = "Configurada"
        else:
            public_key_text = "No configurada"
            if service.public_key_error:
                public_key_text = f"No configurada — {service.public_key_error}"
        self._set_value("license_public_key", public_key_text)
        self._set_value(
            "license_path",
            service.license_path or "Ruta predeterminada del sistema",
        )
        self.txt_installation_id.setText(service.installation_id)
        self.txt_installation_id.setToolTip(
            f"Instalación: {service.installation_id}"
        )

    def _refresh_modules(self) -> None:
        service = self.license_service
        for module in SystemModule:
            active = True if service is None else service.is_module_active(module.value)
            indicator = self._module_indicators.get(module.value)
            if indicator is None:
                continue
            if active:
                indicator.setPixmap(
                    IconProvider.get_icon(
                        AppIcon.STATE_SUCCESS,
                        color=self._tokens.semantic_success,
                    ).pixmap(14, 14)
                )
                indicator.setToolTip(f"Módulo '{module.value}' activo.")
            else:
                indicator.setPixmap(
                    IconProvider.get_icon(
                        AppIcon.LOCK_LOCKED,
                        color=self._tokens.text_disabled,
                    ).pixmap(14, 14)
                )
                indicator.setToolTip(
                    f"Módulo '{module.value}' restringido por la licencia."
                )

    def _clear_license_values(self) -> None:
        for key in (
            "license_customer",
            "license_id",
            "license_product",
            "license_kid",
            "license_issued",
            "license_lease",
            "license_grace",
            "license_public_key",
            "license_path",
        ):
            self._set_value(key, "--")
        self.txt_installation_id.clear()

    def _set_value(self, key: str, text: str) -> None:
        label = self._value_labels.get(key)
        if label is not None:
            label.setText(text or "--")

    def _copy_installation_id(self) -> None:
        text = self.txt_installation_id.text().strip()
        if not text:
            return
        QApplication.clipboard().setText(text)
        QMessageBox.information(
            self,
            "Identificador copiado",
            "El identificador de instalación se copió al portapapeles.\n"
            "Compártalo con soporte técnico para emitir una licencia.",
        )

    # -------------------------------------------------------------------------
    # Ayuda contextual
    # -------------------------------------------------------------------------
    def show_context_help(self) -> None:
        dialog = ContextHelpDialog(
            title="Ayuda: Información del Sistema",
            subtitle="Qué puede consultar en esta vista y cómo usarlo.",
            sections=self._help_sections(),
            parent=self,
        )
        dialog.exec()

    def _help_sections(self) -> list[HelpSection]:
        return [
            HelpSection(
                "Versión y entorno de ejecución",
                "La tarjeta 'Aplicación instalada' muestra la versión del cliente, "
                "el motor de Python, la versión de PySide6/Qt, el sistema operativo "
                "y la ruta desde la que se ejecuta la aplicación.",
                (
                    "Use 'Actualizar' después de instalar una nueva versión o cambiar de entorno.",
                    "La ruta de instalación permite verificar qué binario está en uso.",
                ),
            ),
            HelpSection(
                "Licencia y módulos",
                "La tarjeta 'Licencia instalada' resume el titular, la vigencia, "
                "el período de gracia, la clave pública configurada y la ruta del "
                "archivo de licencia. La tarjeta de módulos indica qué capacidades "
                "están habilitadas.",
                (
                    "Un módulo con candado requiere una licencia que lo incluya.",
                    "El modo desarrollo (bypass) habilita todos los módulos y debe usarse solo en laboratorio.",
                    "Abra 'Licencia...' para cargar un certificado o revisar la activación.",
                ),
            ),
            HelpSection(
                "Soporte y trazabilidad",
                "El identificador de instalación es estable y se utiliza para emitir "
                "una licencia vinculada a este equipo. Cópielo y envíelo al emisor "
                "cuando solicite activación.",
                (
                    "No comparta el archivo de licencia ni la clave privada del emisor.",
                    "Si la licencia aparece vencida, revise la vigencia y el período de gracia.",
                ),
            ),
        ]

    # -------------------------------------------------------------------------
    # Tema
    # -------------------------------------------------------------------------
    def _apply_theme(self, tokens: ThemeTokens) -> None:
        self._tokens = tokens
        self.lbl_title.setStyleSheet(
            f"color: {tokens.text_primary}; font-size: 14px; font-weight: bold;"
        )
        self.lbl_subtitle.setStyleSheet(
            f"color: {tokens.text_secondary}; font-size: 11px;"
        )
        self.lbl_version_banner.setStyleSheet(
            f"color: {tokens.text_secondary}; font-size: 11px;"
        )
        self.lbl_status_message.setStyleSheet(
            f"color: {tokens.text_primary}; font-size: 11px;"
        )
        for label in self._field_labels:
            label.setStyleSheet(
                f"color: {tokens.text_secondary}; font-size: 11px;"
            )
        for label in self._value_labels.values():
            label.setStyleSheet(
                f"color: {tokens.text_primary}; font-size: 11px;"
            )
        self.btn_refresh.setIcon(
            IconProvider.get_icon(AppIcon.ACTION_REFRESH, color=tokens.text_secondary)
        )
        self.btn_license.setIcon(
            IconProvider.get_icon(AppIcon.LICENSE, color=tokens.text_secondary)
        )
        self.btn_copy_id.setIcon(
            IconProvider.get_icon(AppIcon.ACTION_DUPLICATE, color=tokens.text_secondary)
        )
        self._refresh_modules()
