"""
features/witsml_transmission/presentation/views/witsml_server_card.py
Tarjeta de configuración de servidor WITSML con Industrial Slate y QtAwesome.
Totalmente compatible con WitsmlServersContainerWidget (is_optional, btn_fetch, aliases in_*, fetch_data_signal).
"""
from typing import Optional, Dict, Any, List
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QLineEdit,
    QPushButton, QComboBox, QCheckBox, QTabWidget, QDoubleSpinBox, QFrame
)
from PySide6.QtCore import Signal, Qt

from ui.styles.density import DensityManager, DensityMetrics
from ui.styles.icons import AppIcon
from ui.styles.icon_provider import IconProvider
from ui.styles.theme_manager import ThemeManager
from ui.styles.tokens import ThemeTokens
from features.witsml_transmission.domain.models import normalize_tls_version
from features.witsml_transmission.presentation.views.witsml_audit_view import WitsmlAuditTab


class WitsmlServerCard(QWidget):
    """Tarjeta individual para configurar endpoints primarios, secundarios o internos."""

    fetch_data_signal = Signal(dict)
    test_connection_requested = Signal()
    offset_changed = Signal(float)
    query_wells_requested = Signal()
    query_wellbores_requested = Signal(str)
    well_changed = Signal(str, str)  # (uid_well, name_well)

    def __init__(
        self,
        server_key: str = "primary",
        display_name: str = "Servidor WITSML",
        audit_repo=None,
        is_optional: bool = False,
        parent: Optional[QWidget] = None,
        license_service=None,
        **kwargs
    ):
        super().__init__(parent)
        self.server_key = str(server_key or "primary")
        self.display_name = str(display_name or "Servidor WITSML")
        self.audit_repo = audit_repo
        self.is_optional = bool(is_optional)
        self.license_service = license_service or kwargs.get("license_service")

        self.theme_manager = ThemeManager()
        self._density_manager = DensityManager()
        self._tokens: ThemeTokens = self.theme_manager.tokens
        self._density: DensityMetrics = self._density_manager.metrics

        self._setup_ui()
        self._apply_theme(self._tokens)
        self.theme_manager.theme_changed.connect(self._apply_theme)
        self._density_manager.density_changed.connect(self.apply_density)

    def _setup_ui(self):
        self._root_layout = QVBoxLayout(self)
        self._root_layout.setContentsMargins(6, 6, 6, 6)
        self._root_layout.setSpacing(6)

        self.card_frame = QFrame()
        self._card_layout = QVBoxLayout(self.card_frame)
        self._card_layout.setContentsMargins(10, 10, 10, 10)
        self._card_layout.setSpacing(8)

        # 1. Cabecera con Checkbox de Activación
        self._header_layout = QHBoxLayout()
        self.chk_enabled = QCheckBox(f"Habilitar {self.display_name}")
        self.chk_enabled.setStyleSheet("font-weight: bold; font-size: 13px;")
        if not self.is_optional:
            self.chk_enabled.setChecked(True)
        self._header_layout.addWidget(self.chk_enabled, 1)

        self.btn_test = QPushButton(" Probar Conexión")
        self.btn_test.clicked.connect(lambda *_: self.test_connection_requested.emit())
        self._header_layout.addWidget(self.btn_test)
        self._card_layout.addLayout(self._header_layout)

        # 2. Sub-pestañas: Configuración / Auditoría
        self.sub_tabs = QTabWidget()

        # Pestaña Configuración
        tab_config = QWidget()
        self._config_grid = QGridLayout(tab_config)
        grid = self._config_grid
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(6)

        # URL Endpoint
        grid.addWidget(QLabel("URL Endpoint:"), 0, 0)
        self.txt_url = QLineEdit()
        self.txt_url.setPlaceholderText("https://servidor.operadora.com/witsml/services/wmls")
        grid.addWidget(self.txt_url, 0, 1, 1, 3)

        # Usuario y Contraseña
        grid.addWidget(QLabel("Usuario:"), 1, 0)
        self.txt_user = QLineEdit()
        grid.addWidget(self.txt_user, 1, 1)

        grid.addWidget(QLabel("Contraseña:"), 1, 2)
        self.txt_pass = QLineEdit()
        self.txt_pass.setEchoMode(QLineEdit.Password)
        grid.addWidget(self.txt_pass, 1, 3)

        # Tipo de Servidor y Versión SSL
        grid.addWidget(QLabel("Tipo de Servidor:"), 2, 0)
        self.cbo_server_type = QComboBox()
        self.cbo_server_type.addItems(["RN", "1.4.1.1", "1.3.1.1"])
        grid.addWidget(self.cbo_server_type, 2, 1)

        grid.addWidget(QLabel("Versión SSL/TLS:"), 2, 2)
        self.cbo_ssl_version = QComboBox()
        self.cbo_ssl_version.addItems(["TLS v1.2", "TLS v1.3"])
        self.cbo_ssl_version.setToolTip(
            "Solo se permiten TLS 1.2 y TLS 1.3. Los perfiles antiguos con "
            "SSLv3/TLS 1.0/TLS 1.1 se migran a TLS 1.2."
        )
        grid.addWidget(self.cbo_ssl_version, 2, 3)

        # Pozo (Well)
        grid.addWidget(QLabel("Pozo (Well):"), 3, 0)
        self.cbo_well = QComboBox()
        self.cbo_well.setEditable(True)
        grid.addWidget(self.cbo_well, 3, 1)

        self.btn_query_wells = QPushButton(" Consultar")
        self.btn_query_wells.clicked.connect(self._on_fetch_wells_clicked)
        grid.addWidget(self.btn_query_wells, 3, 2)

        # Rama (Wellbore)
        grid.addWidget(QLabel("Rama (Wellbore):"), 4, 0)
        self.cbo_wellbore = QComboBox()
        self.cbo_wellbore.setEditable(True)
        grid.addWidget(self.cbo_wellbore, 4, 1)

        self.btn_query_wellbores = QPushButton(" Consultar")
        self.btn_query_wellbores.clicked.connect(self._on_fetch_wellbores_clicked)
        grid.addWidget(self.btn_query_wellbores, 4, 2)

        # Objeto Log
        grid.addWidget(QLabel("Objeto Log:"), 5, 0)
        self.cbo_log = QComboBox()
        self.cbo_log.setEditable(True)
        grid.addWidget(self.cbo_log, 5, 1)

        # Offset de Profundidad
        grid.addWidget(QLabel("Offset (m):"), 5, 2)
        self.spn_offset = QDoubleSpinBox()
        self.spn_offset.setRange(-99999.0, 99999.0)
        self.spn_offset.setValue(0.0)
        self.spn_offset.valueChanged.connect(self.offset_changed.emit)
        grid.addWidget(self.spn_offset, 5, 3)

        # Seguridad TLS: verificación estricta de certificado por defecto
        self.chk_verify_tls = QCheckBox("Verificar certificado TLS/SSL")
        self.chk_verify_tls.setChecked(True)
        self.chk_verify_tls.setToolTip(
            "Desactive esta opción únicamente para servidores de campo con "
            "certificados autofirmados bajo una red confiable."
        )
        grid.addWidget(self.chk_verify_tls, 6, 0, 1, 4)

        self.sub_tabs.addTab(tab_config, " Parámetros")

        # Pestaña Auditoría Integrada
        if self.audit_repo:
            self.audit_tab = WitsmlAuditTab(
                self.server_key,
                self.audit_repo,
                self,
                license_service=self.license_service,
            )
            self.sub_tabs.addTab(self.audit_tab, " Auditoría SOAP")

        self._card_layout.addWidget(self.sub_tabs)
        self._root_layout.addWidget(self.card_frame)

        # ---------------------------------------------------------------------
        # Aliases de compatibilidad para WitsmlServersContainerWidget
        # ---------------------------------------------------------------------
        self.chk_enable = self.chk_enabled
        self.btn_fetch = self.btn_query_wells  # Alias auditado para btn_fetch

        self.in_url = self.txt_url
        self.in_user = self.txt_user
        self.in_username = self.txt_user
        self.in_pass = self.txt_pass
        self.in_password = self.txt_pass

        self.cb_server_type = self.cbo_server_type
        self.in_server_type = self.cbo_server_type

        self.cb_ssl_version = self.cbo_ssl_version
        self.in_ssl_version = self.cbo_ssl_version

        self.spin_offset = self.spn_offset
        self.in_offset = self.spn_offset

        self.cb_well = self.cbo_well
        self.in_well = self.cbo_well

        self.cb_wellbore = self.cbo_wellbore
        self.in_wellbore = self.cbo_wellbore

        self.cb_log = self.cbo_log
        self.in_log = self.cbo_log

        # Blindaje ante conexiones de textChanged sobre QComboBox
        self.cbo_log.textChanged = self.cbo_log.currentTextChanged
        self.cbo_well.textChanged = self.cbo_well.currentTextChanged
        self.cbo_wellbore.textChanged = self.cbo_wellbore.currentTextChanged

        # El cambio de pozo dispara la consulta de ramas en el contenedor/panel.
        self.cbo_well.currentIndexChanged.connect(self._emit_well_changed)

    def _on_fetch_wells_clicked(self):
        self.query_wells_requested.emit()
        self.fetch_data_signal.emit(self.get_data())

    def _on_fetch_wellbores_clicked(self):
        uid_well = self.current_well_uid
        well_name = self.current_well_name
        if uid_well or well_name:
            self.query_wellbores_requested.emit(uid_well or well_name)
            # El panel escucha well_changed para lanzar la consulta asíncrona.
            self.well_changed.emit(uid_well, well_name)
        self.fetch_data_signal.emit(self.get_data())

    def get_data(self) -> Dict[str, Any]:
        """Retorna el estado de configuración de este servidor, incluidos los UID."""
        well_name = self.cbo_well.currentText().strip()
        wellbore_name = self.cbo_wellbore.currentText().strip()
        log_name = self.cbo_log.currentText().strip()
        uid_well = self.current_well_uid
        uid_wellbore = self.current_wellbore_uid
        uid_log = self.current_log_uid

        return {
            "key": self.server_key,
            "server_key": self.server_key,
            "display_name": self.display_name,
            "enabled": self.chk_enabled.isChecked(),
            "url": self.txt_url.text().strip(),
            "username": self.txt_user.text().strip(),
            "password": self.txt_pass.text(),
            "server_type": self.cbo_server_type.currentText().strip(),
            "ssl_version": self.cbo_ssl_version.currentText().strip(),
            "verify_tls": self.chk_verify_tls.isChecked(),
            "well_name": well_name,
            "name_well": well_name,
            "well_uid": uid_well,
            "uid_well": uid_well,
            "wellbore_name": wellbore_name,
            "name_wellbore": wellbore_name,
            "wellbore_uid": uid_wellbore,
            "uid_wellbore": uid_wellbore,
            "log_name": log_name,
            "name_log": log_name,
            "log_uid": uid_log,
            "uid_log": uid_log,
            "depth_offset": self.spn_offset.value(),
            "offset": self.spn_offset.value(),
            "offset_val": self.spn_offset.value(),
        }

    # -------------------------------------------------------------------------
    # Propiedades de selección (UID estable independiente del nombre visible)
    # -------------------------------------------------------------------------
    @property
    def current_well_uid(self) -> str:
        return str(self.cbo_well.currentData() or "").strip()

    @property
    def current_well_name(self) -> str:
        return self.cbo_well.currentText().strip()

    @property
    def current_wellbore_uid(self) -> str:
        return str(self.cbo_wellbore.currentData() or "").strip()

    @property
    def current_wellbore_name(self) -> str:
        return self.cbo_wellbore.currentText().strip()

    @property
    def current_log_uid(self) -> str:
        return str(self.cbo_log.currentData() or "").strip()

    @property
    def current_log_name(self) -> str:
        return self.cbo_log.currentText().strip()

    def _emit_well_changed(self, *_args):
        self.well_changed.emit(self.current_well_uid, self.current_well_name)

    def _select_by_uid(self, combo: QComboBox, uid: str, name: str = ""):
        """Selecciona un ítem por UID; lo agrega si el servidor aún no lo listó."""
        uid = str(uid or "").strip()
        if not uid:
            if name:
                idx = combo.findText(name)
                if idx >= 0:
                    combo.setCurrentIndex(idx)
            return

        idx = combo.findData(uid)
        if idx < 0:
            combo.addItem(name or uid, uid)
            idx = combo.count() - 1
        combo.setCurrentIndex(idx)

    def get_config(self) -> Dict[str, Any]:
        return self.get_data()

    def set_data(self, cfg: Dict[str, Any]):
        if not isinstance(cfg, dict):
            return

        self.chk_enabled.setChecked(bool(cfg.get("enabled", True if not self.is_optional else False)))
        self.txt_url.setText(str(cfg.get("url", "")))
        self.txt_user.setText(str(cfg.get("username", "")))
        self.txt_pass.setText(str(cfg.get("password", "")))

        st = str(cfg.get("server_type", "RN"))
        idx_st = self.cbo_server_type.findText(st)
        if idx_st >= 0:
            self.cbo_server_type.setCurrentIndex(idx_st)

        ssl = normalize_tls_version(cfg.get("ssl_version", "TLS v1.2"))
        idx_ssl = self.cbo_ssl_version.findText(ssl)
        self.cbo_ssl_version.setCurrentIndex(idx_ssl if idx_ssl >= 0 else 0)

        self.chk_verify_tls.setChecked(bool(cfg.get("verify_tls", True)))

        # Restaurar pozos/ramas/logs con UID aunque todavía no se hayan consultado.
        self.cbo_well.blockSignals(True)
        self.cbo_wellbore.blockSignals(True)
        self.cbo_log.blockSignals(True)
        try:
            well_name = str(cfg.get("name_well", cfg.get("well_name", "")))
            well_uid = str(cfg.get("uid_well", cfg.get("well_uid", "")))
            self._select_by_uid(self.cbo_well, well_uid, well_name)

            wellbore_name = str(cfg.get("name_wellbore", cfg.get("wellbore_name", "")))
            wellbore_uid = str(cfg.get("uid_wellbore", cfg.get("wellbore_uid", "")))
            self._select_by_uid(self.cbo_wellbore, wellbore_uid, wellbore_name)

            log_name = str(cfg.get("log_name", ""))
            log_uid = str(cfg.get("uid_log", cfg.get("log_uid", "")))
            self._select_by_uid(self.cbo_log, log_uid, log_name)
        finally:
            self.cbo_well.blockSignals(False)
            self.cbo_wellbore.blockSignals(False)
            self.cbo_log.blockSignals(False)

        offset_val = cfg.get(
            "offset",
            cfg.get("offset_val", cfg.get("depth_offset", 0.0)),
        )
        try:
            self.spn_offset.setValue(float(offset_val))
        except (ValueError, TypeError):
            self.spn_offset.setValue(0.0)

    def load_config(self, cfg: Dict[str, Any]):
        self.set_data(cfg)

    def set_editing_enabled(self, enabled: bool):
        self.txt_url.setEnabled(enabled)
        self.txt_user.setEnabled(enabled)
        self.txt_pass.setEnabled(enabled)
        self.cbo_server_type.setEnabled(enabled)
        self.cbo_ssl_version.setEnabled(enabled)
        self.chk_verify_tls.setEnabled(enabled)
        self.cbo_well.setEnabled(enabled)
        self.cbo_wellbore.setEnabled(enabled)
        self.cbo_log.setEnabled(enabled)
        self.spn_offset.setEnabled(enabled)
        self.btn_test.setEnabled(enabled)
        self.btn_query_wells.setEnabled(enabled)
        self.btn_query_wellbores.setEnabled(enabled)

    def populate_wells(self, wells: List[Any]):
        """Puebla pozos conservando el UID como dato y dispara la carga de ramas."""
        self.cbo_well.blockSignals(True)
        self.cbo_well.clear()
        try:
            for w in wells:
                if isinstance(w, dict):
                    uid = str(w.get("uid", "")).strip()
                    name = str(w.get("name", "")).strip() or uid
                else:
                    uid = str(getattr(w, "uid", "")).strip()
                    name = str(getattr(w, "name", "")).strip() or uid or str(w)
                self.cbo_well.addItem(name, uid)
        finally:
            self.cbo_well.blockSignals(False)

        if self.cbo_well.count() > 0:
            self.cbo_well.setCurrentIndex(0)
            self._emit_well_changed()

    def populate_wellbores(self, wellbores: List[Any]):
        self.cbo_wellbore.blockSignals(True)
        self.cbo_wellbore.clear()
        try:
            for wb in wellbores:
                if isinstance(wb, dict):
                    uid = str(wb.get("uid", "")).strip()
                    name = str(wb.get("name", "")).strip() or uid
                else:
                    uid = str(getattr(wb, "uid", "")).strip()
                    name = str(getattr(wb, "name", "")).strip() or uid or str(wb)
                self.cbo_wellbore.addItem(name, uid)
        finally:
            self.cbo_wellbore.blockSignals(False)

        if self.cbo_wellbore.count() > 0:
            self.cbo_wellbore.setCurrentIndex(0)

    def populate_logs(self, logs: List[Any]):
        self.cbo_log.blockSignals(True)
        self.cbo_log.clear()
        try:
            for lg in logs:
                if isinstance(lg, dict):
                    uid = str(lg.get("uid", "")).strip()
                    name = str(lg.get("name", "")).strip() or uid
                else:
                    uid = str(getattr(lg, "uid", "")).strip()
                    name = str(getattr(lg, "name", "")).strip() or uid or str(lg)
                self.cbo_log.addItem(name, uid)
        finally:
            self.cbo_log.blockSignals(False)

        if self.cbo_log.count() > 0:
            self.cbo_log.setCurrentIndex(0)

    def update_wells(self, wells: List[Any]):
        self.populate_wells(wells)

    def update_wellbores(self, wellbores: List[Any]):
        self.populate_wellbores(wellbores)

    def update_logs(self, logs: List[Any]):
        self.populate_logs(logs)

    def apply_density(self, metrics: DensityMetrics) -> None:
        self._density = metrics
        self._root_layout.setContentsMargins(3, 3, 3, 3)
        self._root_layout.setSpacing(metrics.card_spacing)
        self._card_layout.setContentsMargins(
            metrics.card_margin_h, metrics.card_margin_v,
            metrics.card_margin_h, metrics.card_margin_v,
        )
        self._card_layout.setSpacing(metrics.card_spacing)
        self._header_layout.setSpacing(metrics.card_spacing)
        self._config_grid.setHorizontalSpacing(metrics.layout_spacing)
        self._config_grid.setVerticalSpacing(metrics.card_spacing)
        self._apply_theme(self._tokens)

    def _apply_theme(self, tokens: ThemeTokens):
        self._tokens = tokens
        self.card_frame.setStyleSheet(f"""
            QFrame {{
                background-color: {tokens.bg_surface};
                border: 1px solid {tokens.border_default};
                border-radius: 6px;
            }}
        """)
        self.chk_enabled.setStyleSheet(
            f"color: {tokens.text_primary}; font-size: {self._density.font_size}px; "
            "font-weight: bold;"
        )
        self.btn_test.setIcon(IconProvider.get_icon(AppIcon.SERVER_ACTIVE, color=tokens.border_focus))
        self.btn_query_wells.setIcon(IconProvider.get_icon(AppIcon.ACTION_SEARCH, color=tokens.text_secondary))
        self.btn_query_wellbores.setIcon(IconProvider.get_icon(AppIcon.ACTION_SEARCH, color=tokens.text_secondary))