"""
features/witsml_transmission/presentation/dialogs/connection_test_dialog.py
Diálogo modal de diagnóstico del enlace WITSML y de las capacidades devueltas
por WMLS_GetCap. Usa los tokens, componentes y densidad de Industrial Slate.
"""
from typing import Any, Dict, List, Optional, Tuple

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QBrush, QFontDatabase
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from features.witsml_transmission.domain.models import normalize_tls_version
from shared.presentation.widgets.hmi_status_badge import BadgeSeverity, HmiStatusBadge
from shared.presentation.widgets.industrial_card import IndustrialCard
from ui.styles.density import DensityManager, DensityMetrics
from ui.styles.icon_provider import IconProvider
from ui.styles.icons import AppIcon
from ui.styles.theme_manager import ThemeManager
from ui.styles.tokens import ThemeTokens


class WitsmlConnectionTestDialog(QDialog):
    """Muestra el resultado técnico estructurado de WMLS_GetCap."""

    def __init__(self, server_name: str, data: Dict[str, Any], parent=None):
        super().__init__(parent)
        self.server_name = server_name
        self.data = data or {}
        self._theme_manager = ThemeManager()
        self._density_manager = DensityManager()
        self._tokens: ThemeTokens = self._theme_manager.tokens
        self._density: DensityMetrics = self._density_manager.metrics

        self._styled_labels: List[Tuple[QLabel, str, bool, bool]] = []
        self._grids: List[QGridLayout] = []
        self._cap_functions: Dict[str, Any] = {}
        self._cap_table: Optional[QTableWidget] = None
        self._supp_label: Optional[QLabel] = None
        self._raw_edit: Optional[QTextEdit] = None

        self.setWindowTitle(f"Diagnóstico de conexión WITSML - {server_name}")
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)
        self._configure_dialog_size()

        self._setup_ui()
        self._apply_theme(self._tokens)
        self._theme_manager.theme_changed.connect(self._apply_theme)
        self._density_manager.density_changed.connect(self._apply_density)

    # ------------------------------------------------------------------
    # Construcción de la interfaz
    # ------------------------------------------------------------------
    def _configure_dialog_size(self) -> None:
        screen = None
        if self.parent() is not None:
            screen = self.parent().screen()
        if screen is None:
            screen = QApplication.primaryScreen()
        if screen is not None:
            area = screen.availableGeometry()
            width = max(640, min(int(area.width() * 0.58), area.width() - 32))
            height = max(480, min(int(area.height() * 0.80), area.height() - 32))
            self.resize(width, height)
            self.setMinimumSize(min(600, width), min(440, height))
        else:
            self.resize(720, 560)
            self.setMinimumSize(600, 440)

    def _setup_ui(self) -> None:
        self._root_layout = QVBoxLayout(self)
        self._root_layout.setContentsMargins(
            self._density.dialog_margin_h,
            self._density.dialog_margin_v,
            self._density.dialog_margin_h,
            self._density.dialog_margin_v,
        )
        self._root_layout.setSpacing(self._density.dialog_spacing)

        self._status_card = self._build_status_card()
        self._root_layout.addWidget(self._status_card)

        self._tabs = QTabWidget()
        self._tabs.addTab(
            self._build_summary_tab(),
            IconProvider.get_icon(AppIcon.NAV_HEALTH, color=self._tokens.border_focus),
            "Resumen",
        )
        self._tabs.addTab(
            self._build_capabilities_tab(),
            IconProvider.get_icon(AppIcon.TABLE, color=self._tokens.border_focus),
            "Funciones y objetos",
        )
        self._tabs.addTab(
            self._build_raw_tab(),
            IconProvider.get_icon(AppIcon.INFO, color=self._tokens.border_focus),
            "Mensajes y XML",
        )
        self._root_layout.addWidget(self._tabs, 1)

        self._footer_layout = QHBoxLayout()
        self._footer_layout.addStretch(1)
        self._btn_close = QPushButton("Cerrar")
        self._btn_close.setDefault(True)
        self._btn_close.clicked.connect(self.accept)
        self._footer_layout.addWidget(self._btn_close)
        self._root_layout.addLayout(self._footer_layout)

    def _build_status_card(self) -> IndustrialCard:
        is_ok = bool(self.data.get("success", False))
        card = IndustrialCard(
            "Resultado del diagnóstico",
            AppIcon.NAV_HEALTH,
            "Contexto de conexión aplicado por el cliente",
        )
        self._status_badge = HmiStatusBadge(
            text="ENLACE ESTABLECIDO" if is_ok else "FALLO DE ENLACE",
            severity=BadgeSeverity.SUCCESS if is_ok else BadgeSeverity.ERROR,
            icon_ref=AppIcon.STATE_SUCCESS if is_ok else AppIcon.STATE_ERROR,
        )
        card.add_header_widget(self._status_badge)

        grid = self._new_grid()

        ssl_text = self._selected_tls_text()
        verify_text = self._verify_tls_text()
        latency_text = self._latency_text(
            self.data.get("latency_get_cap_ms", self.data.get("latency_ms"))
        )
        self._add_row(grid, 0, "Servidor:", self._value_label(self.server_name, "primary", bold=True))
        self._add_row(
            grid,
            1,
            "Endpoint:",
            self._value_label(str(self.data.get("url") or "No informado"), "primary"),
        )
        self._add_row(
            grid,
            2,
            "TLS configurado:",
            self._value_label(ssl_text, "accent", bold=True),
        )
        self._add_row(
            grid,
            3,
            "Verificación de certificado:",
            self._value_label(
                verify_text,
                self._verify_tls_role(),
                bold=True,
            ),
        )
        self._add_row(
            grid,
            4,
            "Resultado del enlace:",
            self._value_label(
                "Enlace establecido" if is_ok else "Fallo de enlace",
                "success" if is_ok else "error",
                bold=True,
            ),
        )
        self._add_row(
            grid,
            5,
            "Latencia WMLS_GetCap:",
            self._value_label(latency_text, "info", bold=True),
        )

        message = str(
            self.data.get("message")
            or self.data.get("supp_msg")
            or self.data.get("error")
            or ""
        ).strip()
        if message:
            grid.addWidget(
                self._value_label(
                    message,
                    "success" if is_ok else "error",
                ),
                6,
                0,
                1,
                2,
            )
        card.add_layout(grid)
        return card

    def _build_summary_tab(self) -> QWidget:
        content = QWidget()
        self._summary_layout = QVBoxLayout(content)
        self._summary_layout.setContentsMargins(0, 0, 0, 0)
        self._summary_layout.setSpacing(self._density.card_spacing)

        self._summary_layout.addWidget(self._build_connection_card())
        self._summary_layout.addWidget(self._build_server_card())
        self._summary_layout.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(content)

        tab = QWidget()
        tab_layout = QVBoxLayout(tab)
        tab_layout.setContentsMargins(0, 0, 0, 0)
        tab_layout.setSpacing(0)
        tab_layout.addWidget(scroll)
        return tab

    def _build_connection_card(self) -> IndustrialCard:
        card = IndustrialCard(
            "Conectividad y protocolo",
            AppIcon.NAV_CONNECTIONS,
        )
        grid = self._new_grid()
        cap = self._cap_info()

        versions = self._as_text_list(
            self.data.get("supported_versions")
            or self.data.get("versions")
            or cap.get("versions")
        )
        active_version = (
            self.data.get("active_data_version")
            or self.data.get("data_version")
            or "No informado"
        )
        latency_version = self._latency_text(
            self.data.get("latency_get_version_ms"),
            missing="No disponible (no consultado)",
        )
        latency_cap = self._latency_text(
            self.data.get("latency_get_cap_ms", self.data.get("latency_ms"))
        )
        latency_text = (
            f"WMLS_GetVersion: {latency_version}  |  "
            f"WMLS_GetCap: {latency_cap}"
        )

        self._add_row(
            grid,
            0,
            "Endpoint del servidor:",
            self._value_label(str(self.data.get("url") or "No informado"), "primary"),
        )
        self._add_row(
            grid,
            1,
            "TLS seleccionado:",
            self._value_label(self._selected_tls_text(), "accent", bold=True),
        )
        self._add_row(
            grid,
            2,
            "Verificación TLS:",
            self._value_label(
                self._verify_tls_text(),
                self._verify_tls_role(),
            ),
        )
        self._add_row(
            grid,
            3,
            "Latencias por llamada:",
            self._value_label(latency_text, "info"),
        )
        self._add_row(
            grid,
            4,
            "Versiones soportadas:",
            self._value_label(
                ", ".join(versions) if versions else "No informado",
                "primary",
                bold=True,
            ),
        )
        self._add_row(
            grid,
            5,
            "Esquema consultado:",
            self._value_label(f"dataVersion={active_version}", "primary", bold=True),
        )
        card.add_layout(grid)
        return card

    def _build_server_card(self) -> IndustrialCard:
        card = IndustrialCard(
            "Identificación del servidor",
            AppIcon.SERVER_ACTIVE,
            "Datos declarados en capServer",
        )
        grid = self._new_grid()
        cap = self._cap_info()

        contact_name = str(cap.get("contact_name") or "").strip()
        contact_email = str(cap.get("contact_email") or "").strip()
        if contact_name and contact_email:
            contact_text = f"{contact_name} ({contact_email})"
        else:
            contact_text = contact_name or contact_email or "Sin contacto registrado"

        self._add_row(
            grid,
            0,
            "Fabricante / proveedor:",
            self._value_label(
                str(cap.get("vendor") or "No especificado por el servidor"),
                "accent",
                bold=True,
            ),
        )
        self._add_row(
            grid,
            1,
            "Nombre del servidor:",
            self._value_label(str(cap.get("server_name") or self.server_name), "primary"),
        )
        self._add_row(
            grid,
            2,
            "Versión / build:",
            self._value_label(str(cap.get("version") or "No informada"), "primary"),
        )
        self._add_row(
            grid,
            3,
            "Contacto / administrador:",
            self._value_label(contact_text, "primary"),
        )
        self._add_row(
            grid,
            4,
            "Hora del diagnóstico:",
            self._value_label(
                str(self.data.get("timestamp") or "No informado"),
                "secondary",
            ),
        )
        card.add_layout(grid)
        return card

    def _build_capabilities_tab(self) -> QWidget:
        tab = QWidget()
        self._capabilities_layout = QVBoxLayout(tab)
        self._capabilities_layout.setContentsMargins(0, 0, 0, 0)
        self._capabilities_layout.setSpacing(self._density.card_spacing)

        limits_card = IndustrialCard(
            "Reglas y límites operativos",
            AppIcon.SETTINGS,
        )
        grid = self._new_grid()
        cap = self._cap_info()

        cascaded = cap.get("cascaded_delete")
        if cascaded is None:
            cascaded_text = "No informado"
            cascaded_role = "secondary"
        else:
            enabled = str(cascaded).strip().lower() in ("true", "1", "yes", "on")
            cascaded_text = "Habilitado" if enabled else "Deshabilitado"
            cascaded_role = "success" if enabled else "secondary"

        self._add_row(
            grid,
            0,
            "Borrado en cascada (cascadedDelete):",
            self._value_label(cascaded_text, cascaded_role, bold=True),
        )
        self._add_row(
            grid,
            1,
            "Máximo de nodos (maxReturnNodes):",
            self._value_label(
                str(cap.get("max_return_nodes") or "Sin límite"),
                "primary",
            ),
        )
        self._add_row(
            grid,
            2,
            "Puntos máximos (maxDataPoints):",
            self._value_label(
                str(cap.get("max_data_points") or "Sin límite"),
                "primary",
            ),
        )
        limits_card.add_layout(grid)
        self._capabilities_layout.addWidget(limits_card)

        lbl_table = self._field_label(
            "Funciones WSDL y objetos petroleros soportados:",
            bold=True,
        )
        self._capabilities_layout.addWidget(lbl_table)

        self._cap_table = QTableWidget(0, 2)
        self._cap_table.setHorizontalHeaderLabels(
            ["Función WSDL", "Objetos de datos habilitados"]
        )
        self._cap_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeToContents
        )
        self._cap_table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.Stretch
        )
        self._cap_table.verticalHeader().setVisible(False)
        self._cap_table.verticalHeader().setDefaultSectionSize(
            self._density.table_row_height
        )
        self._cap_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self._cap_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self._cap_table.setAlternatingRowColors(True)
        self._cap_table.setWordWrap(False)
        self._capabilities_layout.addWidget(self._cap_table, 1)

        self._cap_functions = self._cap_info().get("functions") or {}
        self._populate_capabilities_table()
        return tab

    def _build_raw_tab(self) -> QWidget:
        tab = QWidget()
        self._raw_layout = QVBoxLayout(tab)
        self._raw_layout.setContentsMargins(0, 0, 0, 0)
        self._raw_layout.setSpacing(self._density.card_spacing)

        self._raw_layout.addWidget(
            self._field_label("Mensaje suplementario WSDL (SuppMsgOut):", bold=True)
        )
        self._supp_label = QLabel(
            str(self.data.get("supp_msg") or "Sin mensajes suplementarios")
        )
        self._supp_label.setWordWrap(True)
        self._supp_label.setTextFormat(Qt.PlainText)
        self._raw_layout.addWidget(self._supp_label)

        self._raw_layout.addWidget(
            self._field_label(
                "XML de capacidades del servidor (CapabilitiesOut):",
                bold=True,
            )
        )
        self._raw_edit = QTextEdit()
        self._raw_edit.setReadOnly(True)
        self._raw_edit.setAcceptRichText(False)
        raw_content = (
            self.data.get("raw_capabilities")
            or self.data.get("raw_xml")
            or self.data.get("error")
            or "Sin datos XML retornados."
        )
        self._raw_edit.setText(str(raw_content))
        self._raw_layout.addWidget(self._raw_edit, 1)
        return tab

    # ------------------------------------------------------------------
    # Utilidades de presentación
    # ------------------------------------------------------------------
    def _new_grid(self) -> QGridLayout:
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(self._density.layout_spacing)
        grid.setVerticalSpacing(self._density.card_spacing)
        grid.setColumnStretch(1, 1)
        self._grids.append(grid)
        return grid

    def _add_row(
        self,
        grid: QGridLayout,
        row: int,
        field_text: str,
        value_label: QLabel,
    ) -> None:
        grid.addWidget(self._field_label(field_text), row, 0)
        grid.addWidget(value_label, row, 1)

    def _field_label(self, text: str, bold: bool = False) -> QLabel:
        label = QLabel(text)
        label.setWordWrap(True)
        self._styled_labels.append((label, "secondary", bold, True))
        return label

    def _value_label(
        self,
        text: str,
        role: str = "primary",
        bold: bool = False,
    ) -> QLabel:
        label = QLabel(text)
        label.setWordWrap(True)
        label.setTextFormat(Qt.PlainText)
        self._styled_labels.append((label, role, bold, False))
        return label

    def _style_label(
        self,
        label: QLabel,
        role: str,
        bold: bool,
        small: bool,
    ) -> None:
        color_map = {
            "primary": self._tokens.text_primary,
            "secondary": self._tokens.text_secondary,
            "disabled": self._tokens.text_disabled,
            "success": self._tokens.semantic_success,
            "warning": self._tokens.semantic_warning,
            "error": self._tokens.semantic_error,
            "info": self._tokens.semantic_info,
            "accent": self._tokens.accent_primary,
        }
        color = color_map.get(role, self._tokens.text_primary)
        font_size = (
            self._density.font_size_small if small else self._density.font_size
        )
        weight = "font-weight: bold;" if bold else ""
        label.setStyleSheet(
            f"color: {color}; font-size: {font_size}px; {weight} "
            "background-color: transparent;"
        )

    def _cap_info(self) -> Dict[str, Any]:
        cap = self.data.get("cap_info")
        return cap if isinstance(cap, dict) else {}

    def _selected_tls_text(self) -> str:
        raw_ssl = self.data.get("ssl_protocol")
        if raw_ssl is None or not str(raw_ssl).strip():
            return "No informado"
        return normalize_tls_version(str(raw_ssl).strip())

    def _verify_tls_enabled(self) -> bool:
        raw_verify = self.data.get("verify_tls")
        if isinstance(raw_verify, str):
            return raw_verify.strip().lower() in ("true", "1", "yes", "on")
        return bool(raw_verify)

    def _verify_tls_text(self) -> str:
        raw_verify = self.data.get("verify_tls")
        if raw_verify is None:
            return "No informado"
        if self._verify_tls_enabled():
            return "Activada (CA del sistema)"
        return "Desactivada (certificado autofirmado)"

    def _verify_tls_role(self) -> str:
        if self.data.get("verify_tls") is None:
            return "secondary"
        return "success" if self._verify_tls_enabled() else "warning"

    @staticmethod
    def _latency_text(value: Any, missing: str = "No disponible") -> str:
        if value is None:
            return missing
        try:
            return f"{float(value):.1f} ms"
        except (TypeError, ValueError):
            return missing

    @staticmethod
    def _as_text_list(value: Any) -> List[str]:
        if value is None:
            return []
        if isinstance(value, str):
            return [value] if value.strip() else []
        if isinstance(value, (list, tuple, set)):
            return [str(item) for item in value if str(item).strip()]
        return [str(value)]

    @staticmethod
    def _format_objects(objects: Any) -> str:
        if objects is None:
            return "No informado"
        if isinstance(objects, str):
            return objects.strip() or "No informado"
        if isinstance(objects, (list, tuple, set)):
            items = [str(item) for item in objects if str(item).strip()]
            return ", ".join(items) if items else "Todos los objetos del esquema"
        return str(objects)

    def _populate_capabilities_table(self) -> None:
        if self._cap_table is None:
            return
        self._cap_table.setRowCount(0)

        functions = self._cap_functions
        if isinstance(functions, dict):
            items = list(functions.items())
        elif isinstance(functions, (list, tuple)):
            items = [(str(name), None) for name in functions]
        else:
            items = []

        if not items:
            self._cap_table.insertRow(0)
            self._cap_table.setItem(
                0,
                0,
                self._table_item("Sin funciones declaradas", "secondary", bold=True),
            )
            self._cap_table.setItem(
                0,
                1,
                self._table_item(
                    "No informado por el servidor",
                    "secondary",
                ),
            )
            return

        for fn_name, objects in items:
            row = self._cap_table.rowCount()
            self._cap_table.insertRow(row)
            fn_text = str(fn_name)
            if not fn_text.upper().startswith("WMLS_"):
                fn_text = f"WMLS_{fn_text}"
            self._cap_table.setItem(
                row,
                0,
                self._table_item(fn_text, "accent", bold=True),
            )

            objects_text = self._format_objects(objects)
            object_role = "success" if "log" in objects_text.lower() else "primary"
            self._cap_table.setItem(
                row,
                1,
                self._table_item(objects_text, object_role),
            )

    def _table_item(
        self,
        text: str,
        role: str,
        bold: bool = False,
    ) -> QTableWidgetItem:
        color_map = {
            "primary": self._tokens.text_primary,
            "secondary": self._tokens.text_secondary,
            "success": self._tokens.semantic_success,
            "accent": self._tokens.accent_primary,
        }
        item = QTableWidgetItem(text)
        item.setForeground(QBrush(QColor(color_map.get(role, self._tokens.text_primary))))
        if bold:
            font = item.font()
            font.setBold(True)
            item.setFont(font)
        return item

    # ------------------------------------------------------------------
    # Tema y densidad
    # ------------------------------------------------------------------
    def _apply_theme(self, tokens: ThemeTokens) -> None:
        self._tokens = tokens
        for index, icon_ref in enumerate(
            (AppIcon.NAV_HEALTH, AppIcon.TABLE, AppIcon.INFO)
        ):
            if index < self._tabs.count():
                self._tabs.setTabIcon(
                    index,
                    IconProvider.get_icon(icon_ref, color=tokens.border_focus),
                )
        for label, role, bold, small in self._styled_labels:
            self._style_label(label, role, bold, small)

        if self._supp_label is not None:
            self._supp_label.setStyleSheet(
                f"color: {tokens.semantic_info}; "
                f"background-color: {tokens.bg_elevated}; "
                f"border: 1px solid {tokens.border_default}; "
                f"border-radius: 4px; "
                f"padding: {self._density.card_margin_v}px "
                f"{self._density.card_margin_h}px; "
                f"font-size: {self._density.font_size_small}px;"
            )

        if self._raw_edit is not None:
            fixed_font = QFontDatabase.systemFont(QFontDatabase.FixedFont)
            self._raw_edit.setFont(fixed_font)

        self._populate_capabilities_table()

    def _apply_density(self, metrics: DensityMetrics) -> None:
        self._density = metrics
        self._root_layout.setContentsMargins(
            metrics.dialog_margin_h,
            metrics.dialog_margin_v,
            metrics.dialog_margin_h,
            metrics.dialog_margin_v,
        )
        self._root_layout.setSpacing(metrics.dialog_spacing)
        self._summary_layout.setSpacing(metrics.card_spacing)
        self._capabilities_layout.setSpacing(metrics.card_spacing)
        self._raw_layout.setSpacing(metrics.card_spacing)
        self._footer_layout.setSpacing(metrics.layout_spacing)
        for grid in self._grids:
            grid.setHorizontalSpacing(metrics.layout_spacing)
            grid.setVerticalSpacing(metrics.card_spacing)
        if self._cap_table is not None:
            self._cap_table.verticalHeader().setDefaultSectionSize(
                metrics.table_row_height
            )
        self._apply_theme(self._tokens)
