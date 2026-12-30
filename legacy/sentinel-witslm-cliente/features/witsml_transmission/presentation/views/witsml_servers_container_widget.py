"""
features/witsml_transmission/presentation/views/witsml_servers_container_widget.py
Contenedor desplazable de tarjetas de servidores WITSML:
- Servidor Primario (Obligatorio)
- Servidor Secundario de Respaldo (Opcional)
- Servidor Interno de Operador (Opcional)
"""
from typing import Dict, Any, Optional
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QScrollArea, QFrame
)
from PySide6.QtCore import Signal

from ui.styles.density import DensityManager, DensityMetrics
from features.witsml_transmission.presentation.views.witsml_server_card import WitsmlServerCard
from features.witsml_transmission.domain.models import ServerTargetConfig
from features.witsml_transmission.ports.witsml_repository import WitsmlAuditRepositoryPort


class WitsmlServersContainerWidget(QWidget):
    fetch_data_requested = Signal(str, dict)        # (server_key, server_data_dict)
    test_connection_requested = Signal(str, dict)   # (server_key, server_data_dict)
    well_changed = Signal(str, str, str)            # (server_key, uid_well, name_well)
    field_mutated = Signal()

    def __init__(
        self,
        audit_repo: WitsmlAuditRepositoryPort,
        parent=None,
        license_service=None,
    ):
        super().__init__(parent)
        self.audit_repo = audit_repo
        self.license_service = license_service
        self._density_manager = DensityManager()
        self._density: DensityMetrics = self._density_manager.metrics
        self._setup_ui()
        self._wire_internal_signals()
        self._density_manager.density_changed.connect(self.apply_density)

    def _setup_ui(self):
        self._root_layout = QVBoxLayout(self)
        self._root_layout.setContentsMargins(0, 0, 0, 0)
        self._root_layout.setSpacing(0)

        # 1. QScrollArea persistente
        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setStyleSheet("QScrollArea { background-color: transparent; }")

        # 2. Contenedor interno
        self.container = QWidget(self.scroll)
        self.c_lay = QVBoxLayout(self.container)
        self.c_lay.setContentsMargins(4, 4, 8, 4)
        self.c_lay.setSpacing(self._density.card_spacing)

        # 3. Servidores
        self.card_primary = WitsmlServerCard(
            "primary", "Servidor WITSML Primario", self.audit_repo,
            is_optional=False, parent=self.container,
            license_service=self.license_service,
        )
        self.c_lay.addWidget(self.card_primary)

        self.card_secondary = WitsmlServerCard(
            "secondary", "Servidor WITSML Secundario", self.audit_repo,
            is_optional=True, parent=self.container,
            license_service=self.license_service,
        )
        self.c_lay.addWidget(self.card_secondary)

        self.card_internal = WitsmlServerCard(
            "internal", "Servidor WITSML Interno", self.audit_repo,
            is_optional=True, parent=self.container,
            license_service=self.license_service,
        )
        self.c_lay.addWidget(self.card_internal)

        self.c_lay.addStretch()
        self.scroll.setWidget(self.container)
        self._root_layout.addWidget(self.scroll)

    def apply_density(self, metrics: DensityMetrics) -> None:
        self._density = metrics
        self.c_lay.setContentsMargins(2, 2, 4, 2)
        self.c_lay.setSpacing(metrics.card_spacing)
        for card in (self.card_primary, self.card_secondary, self.card_internal):
            apply_density = getattr(card, "apply_density", None)
            if callable(apply_density):
                apply_density(metrics)

    def _wire_internal_signals(self):
        cards = [
            ("primary", self.card_primary),
            ("secondary", self.card_secondary),
            ("internal", self.card_internal),
        ]

        for key, card in cards:
            # 1. Petición de obtención de pozos
            if hasattr(card, "fetch_requested"):
                card.fetch_requested.connect(
                    lambda *_, k=key, c=card: self.fetch_data_requested.emit(str(k), c.get_data())
                )
            elif hasattr(card, "btn_fetch") and card.btn_fetch:
                card.btn_fetch.clicked.connect(
                    lambda *_, k=key, c=card: self.fetch_data_requested.emit(str(k), c.get_data())
                )

            # 2. Petición de prueba rápida de enlace
            if hasattr(card, "test_connection_requested"):
                card.test_connection_requested.connect(
                    lambda *_, k=key, c=card: self.test_connection_requested.emit(str(k), c.get_data())
                )

            # 3. Notificación de cambio de pozo seleccionado
            if hasattr(card, "well_changed"):
                card.well_changed.connect(
                    lambda uid, name, k=key: self.well_changed.emit(str(k), str(uid), str(name))
                )

            # Para campos de texto (QLineEdit)
            for field in [card.in_url, card.in_user, card.in_pass]:
                if hasattr(field, 'textChanged'):
                    field.textChanged.connect(lambda *_: self.field_mutated.emit())

            # Para selectores (QComboBox / QDoubleSpinBox)
            for combo in [card.in_server_type, card.in_ssl_version, card.in_well, card.in_wellbore, card.in_log]:
                if hasattr(combo, 'currentTextChanged'):
                    combo.currentTextChanged.connect(lambda *_: self.field_mutated.emit())
                elif hasattr(combo, 'textChanged'):
                    combo.textChanged.connect(lambda *_: self.field_mutated.emit())

            if hasattr(card.in_offset, 'valueChanged'):
                card.in_offset.valueChanged.connect(lambda *_: self.field_mutated.emit())   

            # 4. Mutación de campos para marcar perfil como modificado (*)
            card.cbo_server_type.currentIndexChanged.connect(lambda *_: self.field_mutated.emit())
            card.cb_ssl_version.currentIndexChanged.connect(lambda *_: self.field_mutated.emit())
            card.in_url.textChanged.connect(lambda *_: self.field_mutated.emit())
            card.in_user.textChanged.connect(lambda *_: self.field_mutated.emit())
            card.in_pass.textChanged.connect(lambda *_: self.field_mutated.emit())
            card.in_log.textChanged.connect(lambda *_: self.field_mutated.emit())
            card.spin_offset.valueChanged.connect(lambda *_: self.field_mutated.emit())

            if card.chk_enable:
                card.chk_enable.toggled.connect(lambda *_: self.field_mutated.emit())

        # Herencia de offsets
        if hasattr(self.card_primary, "offset_changed"):
            self.card_primary.offset_changed.connect(self._propagate_offset_inheritance)
            
    def _propagate_offset_inheritance(self, offset_val: float):
        if hasattr(self.card_secondary, "chk_inherit_offset") and self.card_secondary.chk_inherit_offset:
            if self.card_secondary.chk_inherit_offset.isChecked():
                self.card_secondary.spin_offset.blockSignals(True)
                self.card_secondary.spin_offset.setValue(offset_val)
                self.card_secondary.spin_offset.blockSignals(False)

        if hasattr(self.card_internal, "chk_inherit_offset") and self.card_internal.chk_inherit_offset:
            if self.card_internal.chk_inherit_offset.isChecked():
                self.card_internal.spin_offset.blockSignals(True)
                self.card_internal.spin_offset.setValue(offset_val)
                self.card_internal.spin_offset.blockSignals(False)

    def get_all_servers_data(self) -> Dict[str, Any]:
        return {
            "primary": self.card_primary.get_data(),
            "secondary": self.card_secondary.get_data(),
            "internal": self.card_internal.get_data(),
        }

    def get_active_targets(self) -> list:
        """Construye los destinos habilitados con UID, seguridad y offsets."""
        targets = []
        for key in ("primary", "secondary", "internal"):
            card = self.get_card(key)
            if not card:
                continue
            data = card.get_data()
            if not data.get("enabled") or not str(data.get("url", "")).strip():
                continue
            targets.append(ServerTargetConfig(
                key=str(key),
                display_name=str(data.get("display_name") or key),
                url=str(data.get("url", "")).strip(),
                username=str(data.get("username", "")).strip(),
                password=str(data.get("password", "")),
                server_type=str(data.get("server_type", "RN")),
                ssl_version=str(data.get("ssl_version", "TLS v1.2")),
                verify_tls=bool(data.get("verify_tls", True)),
                offset=float(data.get("offset", 0.0) or 0.0),
                uid_well=str(data.get("uid_well", "")).strip(),
                name_well=str(data.get("name_well", "")).strip(),
                uid_wellbore=str(data.get("uid_wellbore", "")).strip(),
                name_wellbore=str(data.get("name_wellbore", "")).strip(),
                uid_log=str(data.get("uid_log", "")).strip(),
                name_log=str(data.get("name_log", data.get("log_name", ""))).strip(),
                enabled=True,
            ))
        return targets

    def set_all_servers_data(self, data: Dict[str, Any]):
        if "primary" in data and self.card_primary:
            self.card_primary.set_data(data["primary"])
        if "secondary" in data and self.card_secondary:
            self.card_secondary.set_data(data["secondary"])
        if "internal" in data and self.card_internal:
            self.card_internal.set_data(data["internal"])

    def set_index_mode(self, mode: Any):
        is_time = mode if isinstance(mode, bool) else (str(mode).lower() in ("time", "date time", "true", "1"))
        for card in (self.card_primary, self.card_secondary, self.card_internal):
            if card and hasattr(card, "set_index_mode"):
                card.set_index_mode(is_time)

    def set_loading_state(self, server_key: str, loading: bool):
        card = self.get_card(server_key)
        if card and hasattr(card, "set_loading"):
            card.set_loading(loading)

    def set_editing_enabled(self, enabled: bool):
        for card in (self.card_primary, self.card_secondary, self.card_internal):
            if card and hasattr(card, "set_editing_enabled"):
                card.set_editing_enabled(enabled)

    def set_optional_servers_enabled(self, enabled: bool):
        """Habilita o bloquea servidores secundario/interno según 'multi_server'."""
        for card in (self.card_secondary, self.card_internal):
            if not card:
                continue
            card.setEnabled(enabled)
            card.setToolTip(
                "" if enabled else (
                    "Requiere el módulo 'multi_server' activo en la licencia."
                )
            )
            checkbox = getattr(card, "chk_enabled", None)
            if checkbox is not None and not enabled:
                checkbox.setChecked(False)

    def update_server_wells(self, server_key: str, wells_data: list):
        card = self.get_card(server_key)
        if card and hasattr(card, "populate_wells"):
            card.populate_wells(wells_data)

    def update_server_wellbores(self, server_key: str, wellbores_data: list):
        card = self.get_card(server_key)
        if card and hasattr(card, "populate_wellbores"):
            card.populate_wellbores(wellbores_data)

    def get_card(self, server_key: str) -> Optional[WitsmlServerCard]:
        card_map = {
            "primary": self.card_primary,
            "secondary": self.card_secondary,
            "internal": self.card_internal,
        }
        return card_map.get(str(server_key))