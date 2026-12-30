"""
features/channel_mapping/presentation/dialogs/mapping_wizard_dialog.py
Asistente de Mapeo Inteligente WITS0 -> WITSML con flujo guiado de 3 pasos:
1. Selección (Tarjetas de modo 2x2, panel de herramientas para asignación de índices,
   UOM, Offset y Re-enrutamiento)
2. Validación (Compatible, Revisión requerida, Error bloqueante)
3. Confirmación (Auditoría previa, viñetas de resumen y aplicación de cambios)
Alineado con Arquitectura Hexagonal y Sistema de Diseño Industrial Slate.
Cero emojis en interfaz; uso exclusivo de iconografía vectorial QtAwesome y ThemeTokens.
"""
from typing import Dict, List, Optional, Set, Any, Union
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QStackedWidget,
    QTableWidget, QTableWidgetItem, QHeaderView, QPushButton,
    QLabel, QLineEdit, QComboBox, QCheckBox, QMessageBox, QFrame,
    QAbstractItemView, QInputDialog
)
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor

from shared.presentation.dialogs.base_dialog import BaseIndustrialDialog
from ui.styles.theme_manager import ThemeManager
from ui.styles.tokens import ThemeTokens
from ui.styles.icons import AppIcon
from ui.styles.icon_provider import IconProvider
from shared.domain.uom import convert_value
from shared.licensing.domain.models import SystemModule

from features.channel_mapping.domain.catalogs import DEFAULT_WITS0_CATALOG
from features.channel_mapping.domain.service_profiles import (
    SERVICE_PROFILE_TEMPLATES, resolve_wits_metadata
)
from features.channel_mapping.domain.mapping_validator import (
    WizardChannelCandidate, IndexRole, ValidationSeverity, validate_mapping_candidates
)
from features.channel_mapping.presentation.dialogs.routing_dialogs import RoutingConfigDialog
from features.channel_mapping.presentation.dialogs.uom_conversion_dialog import UomConversionDialog


class ModeCardWidget(QFrame):
    """Tarjeta interactiva para selección de modo en el Paso 1."""
    clicked = Signal(str)

    def __init__(self, key: str, title: str, subtitle: str, icon_enum: Union[AppIcon, str], parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.key = key
        self.is_selected = False
        self._theme = ThemeManager()

        self.setCursor(Qt.PointingHandCursor)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(4)

        header_layout = QHBoxLayout()
        header_layout.setSpacing(8)

        self.lbl_icon = QLabel(self)
        self.lbl_icon.setFixedSize(18, 18)
        self.lbl_icon.setPixmap(IconProvider.get_icon(icon_enum, color=self._theme.tokens.accent_primary).pixmap(18, 18))
        header_layout.addWidget(self.lbl_icon)

        self.lbl_title = QLabel(title, self)
        self.lbl_title.setStyleSheet("font-weight: bold; font-size: 13px;")
        header_layout.addWidget(self.lbl_title, 1)

        layout.addLayout(header_layout)

        self.lbl_subtitle = QLabel(subtitle, self)
        self.lbl_subtitle.setStyleSheet(f"color: {self._theme.tokens.text_secondary}; font-size: 11px;")
        layout.addWidget(self.lbl_subtitle)

        self._update_style()

    def set_selected(self, selected: bool):
        self.is_selected = selected
        self._update_style()

    def _update_style(self):
        tok = self._theme.tokens
        border_col = tok.border_focus if self.is_selected else tok.border_default
        bg_col = tok.bg_elevated if self.is_selected else tok.bg_surface
        self.setStyleSheet(f"""
            ModeCardWidget {{
                background-color: {bg_col};
                border: 1px solid {border_col};
                border-radius: 8px;
            }}
            ModeCardWidget:hover {{
                border: 1px solid {tok.border_focus};
                background-color: {tok.bg_elevated};
            }}
            QLabel {{
                background-color: transparent;
            }}
        """)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self.key)
        super().mousePressEvent(event)


class MappingWizardDialog(BaseIndustrialDialog):
    """Diálogo modal multi-paso del Asistente de Mapeo Inteligente WITS0 -> WITSML."""

    def __init__(
        self,
        existing_codes: Optional[Any] = None,
        parent: Optional[QWidget] = None,
        live_signals: Optional[Any] = None,
        license_service: Optional[Any] = None,
        **kwargs
    ):
        self.license_service = license_service
        # 1. Normalización de códigos existentes
        self.existing_codes = set()
        if existing_codes:
            for c in existing_codes:
                clean_c = str(c).replace(" 🔀", "").strip().zfill(4)
                if clean_c:
                    self.existing_codes.add(clean_c)

        self.live_signals: Dict[str, float] = {}
        if isinstance(live_signals, dict):
            self.live_signals = {str(k).strip().zfill(4): float(v) for k, v in live_signals.items() if v is not None}
        elif isinstance(live_signals, (list, tuple)):
            for item in live_signals:
                if isinstance(item, (tuple, list)) and len(item) >= 2:
                    self.live_signals[str(item[0]).strip().zfill(4)] = float(item[1])
                elif isinstance(item, dict) and 'code' in item:
                    self.live_signals[str(item['code']).strip().zfill(4)] = float(item.get('value', 0.0))

        self._selected_channels: List[Dict[str, Any]] = []
        self._current_step: int = 0
        self._current_mode: str = "templates"
        self._active_candidates: List[WizardChannelCandidate] = []
        self._selected_candidate_cache: Dict[str, Dict[str, Any]] = {}
        self._cards: Dict[str, ModeCardWidget] = {}

        # 2. Invocación de la base BaseIndustrialDialog
        super().__init__(
            title="Asistente de Mapeo Inteligente",
            subtitle="WITS0 a WITSML - Flujo guiado de tres etapas",
            icon_ref=AppIcon.ACTION_WIZARD,
            parent=parent
        )

        self.resize(1120, 740)
        self.setMinimumSize(1000, 660)

        # 3. Construcción de UI y primera carga
        self._setup_wizard_ui()
        self._refresh_selection_table()
        self._apply_dialog_theme(self.theme_manager.tokens)

    def _setup_wizard_ui(self):
        """Construye todos los elementos dentro de self.content_layout."""
        content = self.content_layout

        # -------------------------------------------------------------
        # 1. Stepper / Chips de los 3 Pasos
        # -------------------------------------------------------------
        steps_bar = QHBoxLayout()
        steps_bar.setSpacing(8)
        steps_bar.setContentsMargins(0, 0, 0, 6)

        self.chip_step1 = QLabel("1. Selección", self)
        self.chip_step2 = QLabel("2. Validación", self)
        self.chip_step3 = QLabel("3. Confirmación", self)

        for chip in [self.chip_step1, self.chip_step2, self.chip_step3]:
            chip.setAlignment(Qt.AlignCenter)
            chip.setFixedHeight(26)
            chip.setStyleSheet(f"""
                QLabel {{
                    padding: 4px 14px;
                    border-radius: 13px;
                    font-size: 11px;
                    background-color: {self.theme_manager.tokens.bg_elevated};
                    color: {self.theme_manager.tokens.text_secondary};
                }}
            """)
            steps_bar.addWidget(chip)

        steps_bar.addStretch()
        content.addLayout(steps_bar)

        # -------------------------------------------------------------
        # 2. Contenedor de Páginas (QStackedWidget)
        # -------------------------------------------------------------
        self.stack = QStackedWidget(self)
        self.stack.setStyleSheet(f"background-color: {self.theme_manager.tokens.bg_canvas};")
        content.addWidget(self.stack, 1)

        self._page_step1 = self._build_step1_selection()
        self._page_step2 = self._build_step2_validation()
        self._page_step3 = self._build_step3_confirmation()

        self.stack.addWidget(self._page_step1)
        self.stack.addWidget(self._page_step2)
        self.stack.addWidget(self._page_step3)

        # -------------------------------------------------------------
        # 3. Botonera Inferior (footer_layout)
        # -------------------------------------------------------------
        self.btn_accept.setVisible(False)

        self.lbl_nav_info = QLabel("Seleccione los canales que desea incorporar a la pestaña activa.", self)
        self.lbl_nav_info.setStyleSheet(f"color: {self.theme_manager.tokens.text_secondary}; font-size: 11px; background-color: transparent;")
        self.footer_layout.insertWidget(0, self.lbl_nav_info)

        self.btn_prev = QPushButton("Anterior", self)
        self.btn_prev.setEnabled(False)
        self.btn_prev.setIcon(IconProvider.get_icon(getattr(AppIcon, "ARROW_LEFT", "fa5s.arrow-left"), color=self.theme_manager.tokens.text_secondary))
        self.btn_prev.clicked.connect(self._goto_prev_step)
        self.footer_layout.addWidget(self.btn_prev)

        self.btn_next = QPushButton("Continuar a Validación", self)
        self.btn_next.setDefault(True)
        self.btn_next.setIcon(IconProvider.get_icon(getattr(AppIcon, "ARROW_RIGHT", "fa5s.arrow-right"), color="#FFFFFF"))
        self.btn_next.clicked.connect(self._goto_next_step)
        self.footer_layout.addWidget(self.btn_next)

        self._update_step_chips()

    def _module_active(self, module: SystemModule) -> bool:
        if self.license_service is None:
            return True
        return self.license_service.is_module_active(module.value)

    def _warn_module_required(self, module: SystemModule, action: str) -> None:
        QMessageBox.warning(
            self,
            "Módulo no licenciado",
            f"{action} requiere el módulo '{module.value}' activo en su licencia.",
        )

    def _build_step1_selection(self) -> QWidget:
        """Paso 1: Selección interactiva con herramientas para asignación de índices."""
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(10)

        lbl_title = QLabel("Paso 1 - Seleccionar canales", page)
        lbl_title.setStyleSheet("font-weight: bold; font-size: 14px; background-color: transparent;")
        layout.addWidget(lbl_title)

        lbl_desc = QLabel(
            "Configure canales de telemetría, asignación de índices maestros, UOM, offsets y re-enrutamiento físico.",
            page
        )
        lbl_desc.setStyleSheet(f"color: {self.theme_manager.tokens.text_secondary}; font-size: 12px; background-color: transparent;")
        layout.addWidget(lbl_desc)

        # Cuadrícula 2x2 de Tarjetas
        cards_grid = QGridLayout()
        cards_grid.setSpacing(10)

        card_templates = ModeCardWidget(
            "templates", "Plantillas", "Perfiles operativos existentes", AppIcon.FOLDER_OPEN, page
        )
        card_live = ModeCardWidget(
            "live", "Detectados en vivo", f"Señales del buffer actual ({len(self.live_signals)} activas)", AppIcon.SIGNAL_STREAM, page
        )
        card_catalog = ModeCardWidget(
            "catalog", "Catálogo maestro", "Referencias normalizadas", getattr(AppIcon, "CATALOG", "fa5s.book"), page
        )
        card_indices = ModeCardWidget(
            "indices", "Asignación de índices", "Profundidad y tiempo (curvas seleccionadas)", getattr(AppIcon, "INDEX_FILTER", AppIcon.INDEX_DEPTH), page
        )

        for card in [card_templates, card_live, card_catalog, card_indices]:
            card.clicked.connect(self._on_card_mode_selected)
            self._cards[card.key] = card

        cards_grid.addWidget(card_templates, 0, 0)
        cards_grid.addWidget(card_live, 0, 1)
        cards_grid.addWidget(card_catalog, 1, 0)
        cards_grid.addWidget(card_indices, 1, 1)
        layout.addLayout(cards_grid)
        self._cards["templates"].set_selected(True)

        # -------------------------------------------------------------
        # Panel Especializado de Herramientas de Índices (Visible en modo 'indices')
        # -------------------------------------------------------------
        tok = self.theme_manager.tokens
        self.indices_tools_frame = QFrame(page)
        self.indices_tools_frame.setStyleSheet(f"""
            QFrame {{
                background-color: {tok.bg_surface};
                border: 1px solid {tok.border_focus};
                border-radius: 6px;
            }}
            QLabel {{
                background-color: transparent;
            }}
        """)
        idx_layout = QVBoxLayout(self.indices_tools_frame)
        idx_layout.setContentsMargins(12, 10, 12, 10)
        idx_layout.setSpacing(8)

        # Encabezado del panel de herramientas
        h_idx_title = QHBoxLayout()
        ico_tool = QLabel(self.indices_tools_frame)
        ico_tool.setPixmap(IconProvider.get_icon(getattr(AppIcon, "INDEX_FILTER", AppIcon.INDEX_DEPTH), color=tok.border_focus).pixmap(16, 16))
        lbl_idx_title = QLabel("<b>Herramientas de Asignación de Índices Maestros:</b>", self.indices_tools_frame)
        lbl_idx_title.setStyleSheet("font-size: 12px;")
        h_idx_title.addWidget(ico_tool)
        h_idx_title.addWidget(lbl_idx_title)
        h_idx_title.addStretch()

        self.lbl_badge_depth_quick = QLabel("Profundidad: Sin asignar", self.indices_tools_frame)
        self.lbl_badge_depth_quick.setStyleSheet(f"color: {tok.text_secondary}; font-weight: bold; font-size: 11px;")
        h_idx_title.addWidget(self.lbl_badge_depth_quick)

        self.lbl_badge_time_quick = QLabel("Tiempo: Sin asignar", self.indices_tools_frame)
        self.lbl_badge_time_quick.setStyleSheet(f"color: {tok.text_secondary}; font-weight: bold; font-size: 11px;")
        h_idx_title.addWidget(self.lbl_badge_time_quick)

        idx_layout.addLayout(h_idx_title)

        # Fila de Selectores Rápidos y Botones de Acción
        row_tools = QHBoxLayout()
        row_tools.setSpacing(10)

        # Selector Profundidad
        lbl_d = QLabel("Profundidad:", self.indices_tools_frame)
        self.cmb_depth_quick = QComboBox(self.indices_tools_frame)
        self.cmb_depth_quick.setMinimumWidth(180)
        self.cmb_depth_quick.currentIndexChanged.connect(self._on_quick_depth_changed)
        row_tools.addWidget(lbl_d)
        row_tools.addWidget(self.cmb_depth_quick)

        # Selector Tiempo
        lbl_t = QLabel("Tiempo:", self.indices_tools_frame)
        self.cmb_time_quick = QComboBox(self.indices_tools_frame)
        self.cmb_time_quick.setMinimumWidth(180)
        self.cmb_time_quick.currentIndexChanged.connect(self._on_quick_time_changed)
        row_tools.addWidget(lbl_t)
        row_tools.addWidget(self.cmb_time_quick)

        row_tools.addSpacing(10)

        # Botones directos de fila
        self.btn_mark_depth = QPushButton("Fijar Profundidad", self.indices_tools_frame)
        self.btn_mark_depth.setIcon(IconProvider.get_icon(AppIcon.INDEX_DEPTH, color=tok.semantic_success))
        self.btn_mark_depth.clicked.connect(self._on_mark_selected_as_depth)
        row_tools.addWidget(self.btn_mark_depth)

        self.btn_mark_time = QPushButton("Fijar Tiempo", self.indices_tools_frame)
        self.btn_mark_time.setIcon(IconProvider.get_icon(AppIcon.INDEX_TIME, color=tok.semantic_info))
        self.btn_mark_time.clicked.connect(self._on_mark_selected_as_time)
        row_tools.addWidget(self.btn_mark_time)

        self.btn_clear_index = QPushButton("Quitar Rol", self.indices_tools_frame)
        self.btn_clear_index.setIcon(IconProvider.get_icon(AppIcon.ACTION_REFRESH, color=tok.text_secondary))
        self.btn_clear_index.clicked.connect(self._on_clear_selected_index)
        row_tools.addWidget(self.btn_clear_index)

        row_tools.addStretch()
        idx_layout.addLayout(row_tools)

        self.indices_tools_frame.setVisible(False)
        layout.addWidget(self.indices_tools_frame)

        # Barra de Filtrado Estándar
        filter_bar = QHBoxLayout()
        filter_bar.setSpacing(8)

        self.cmb_template_profile = QComboBox(page)
        for profile_name in SERVICE_PROFILE_TEMPLATES.keys():
            self.cmb_template_profile.addItem(str(profile_name), str(profile_name))

        self.cmb_template_profile.currentIndexChanged.connect(self._refresh_selection_table)
        filter_bar.addWidget(self.cmb_template_profile)

        self.btn_select_all = QPushButton("Seleccionar Todos", page)
        self.btn_select_all.setIcon(IconProvider.get_icon(AppIcon.SELECT_ALL, color=self.theme_manager.tokens.border_focus))
        self.btn_select_all.clicked.connect(self._select_all_rows)
        filter_bar.addWidget(self.btn_select_all)

        self.btn_deselect_all = QPushButton("Deseleccionar", page)
        self.btn_deselect_all.setIcon(IconProvider.get_icon(AppIcon.DESELECT_ALL, color=self.theme_manager.tokens.text_secondary))
        self.btn_deselect_all.clicked.connect(self._deselect_all_rows)
        filter_bar.addWidget(self.btn_deselect_all)

        self.chk_skip_existing = QCheckBox("Omitir canales ya existentes", page)
        self.chk_skip_existing.setChecked(True)
        self.chk_skip_existing.toggled.connect(self._refresh_selection_table)
        filter_bar.addWidget(self.chk_skip_existing)

        filter_bar.addStretch()

        self.txt_search = QLineEdit(page)
        self.txt_search.setPlaceholderText("Buscar código, mnemónico o descripción...")
        self.txt_search.textChanged.connect(self._on_search_text_changed)
        self.txt_search.setFixedWidth(260)
        filter_bar.addWidget(self.txt_search)

        layout.addLayout(filter_bar)

        # Tabla de Selección: 9 Columnas completas
        self.table_selection = QTableWidget(page)
        self.table_selection.setColumnCount(9)
        self.table_selection.setHorizontalHeaderLabels([
            "", "Código WITS0", "Mnemónico", "UOM", "Origen Físico", "Rol de Índice", "Offset", "Descripción", "Acciones"
        ])
        self.table_selection.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table_selection.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table_selection.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table_selection.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.table_selection.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.table_selection.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeToContents)
        self.table_selection.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeToContents)
        self.table_selection.horizontalHeader().setSectionResizeMode(7, QHeaderView.Stretch)
        self.table_selection.horizontalHeader().setSectionResizeMode(8, QHeaderView.ResizeToContents)
        self.table_selection.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table_selection.itemChanged.connect(self._on_item_changed)
        layout.addWidget(self.table_selection, 1)

        return page

    def _build_step2_validation(self) -> QWidget:
        """Paso 2: Validación con Compatible, Revisión requerida, Error bloqueante sin fondos negros."""
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(12)

        lbl_title = QLabel("Paso 2 - Validar el mapeo", page)
        lbl_title.setStyleSheet("font-weight: bold; font-size: 14px; background-color: transparent;")
        layout.addWidget(lbl_title)

        # Panel de las 3 Categorías
        diag_frame = QFrame(page)
        diag_layout = QVBoxLayout(diag_frame)
        diag_layout.setContentsMargins(14, 12, 14, 12)
        diag_layout.setSpacing(10)
        diag_frame.setStyleSheet(f"""
            QFrame {{
                background-color: {self.theme_manager.tokens.bg_surface};
                border: 1px solid {self.theme_manager.tokens.border_default};
                border-radius: 6px;
            }}
            QLabel {{
                background-color: transparent;
            }}
        """)

        tok = self.theme_manager.tokens

        # 1. Compatible
        row_comp = QHBoxLayout()
        ico_comp = QLabel(diag_frame)
        ico_comp.setPixmap(IconProvider.get_icon(getattr(AppIcon, "STATUS_OK", AppIcon.STATE_SUCCESS), color=tok.semantic_success).pixmap(18, 18))
        txt_comp = QLabel(f"<b>Compatible</b><br><span style='font-size:11px; color:{tok.text_secondary};'>La regla está respaldada por el catálogo y las comprobaciones disponibles.</span>", diag_frame)
        row_comp.addWidget(ico_comp)
        row_comp.addWidget(txt_comp, 1)
        diag_layout.addLayout(row_comp)

        # 2. Revisión requerida
        row_warn = QHBoxLayout()
        ico_warn = QLabel(diag_frame)
        ico_warn.setPixmap(IconProvider.get_icon(AppIcon.STATE_WARNING, color=tok.semantic_warning).pixmap(18, 18))
        txt_warn = QLabel(f"<b>Revisión requerida</b><br><span style='font-size:11px; color:{tok.text_secondary};'>Hay diferencias, conversiones o información insuficiente que el operador debe revisar.</span>", diag_frame)
        row_warn.addWidget(ico_warn)
        row_warn.addWidget(txt_warn, 1)
        diag_layout.addLayout(row_warn)

        # 3. Error bloqueante
        row_err = QHBoxLayout()
        ico_err = QLabel(diag_frame)
        ico_err.setPixmap(IconProvider.get_icon(AppIcon.STATE_ERROR, color=tok.semantic_error).pixmap(18, 18))
        txt_err = QLabel(f"<b>Error bloqueante</b><br><span style='font-size:11px; color:{tok.text_secondary};'>El mapeo incumple una regla obligatoria y no puede confirmarse todavía.</span>", diag_frame)
        row_err.addWidget(ico_err)
        row_err.addWidget(txt_err, 1)
        diag_layout.addLayout(row_err)

        layout.addWidget(diag_frame)

        # Asignación Opcional de Índices Maestros en Paso 2
        idx_panel = QHBoxLayout()
        idx_panel.setSpacing(12)

        lbl_depth = QLabel("Índice de Profundidad Maestro:", page)
        lbl_depth.setStyleSheet("background-color: transparent;")
        self.cmb_depth_index = QComboBox(page)
        idx_panel.addWidget(lbl_depth)
        idx_panel.addWidget(self.cmb_depth_index, 1)

        lbl_time = QLabel("Índice de Tiempo Maestro:", page)
        lbl_time.setStyleSheet("background-color: transparent;")
        self.cmb_time_index = QComboBox(page)
        idx_panel.addWidget(lbl_time)
        idx_panel.addWidget(self.cmb_time_index, 1)

        layout.addLayout(idx_panel)

        # Tabla de Hallazgos
        self.table_findings = QTableWidget(page)
        self.table_findings.setColumnCount(4)
        self.table_findings.setHorizontalHeaderLabels(["Severidad", "Canal / Regla", "Mensaje", "Acción Sugerida"])
        self.table_findings.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table_findings.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table_findings.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.table_findings.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.table_findings.setSelectionBehavior(QAbstractItemView.SelectRows)
        layout.addWidget(self.table_findings, 1)

        return page

    def _build_step3_confirmation(self) -> QWidget:
        """Paso 3: Confirmación de cambios con viñetas y tabla previa sin fondos negros."""
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(10)

        lbl_title = QLabel("Paso 3 - Confirmar cambios", page)
        lbl_title.setStyleSheet("font-weight: bold; font-size: 14px; background-color: transparent;")
        layout.addWidget(lbl_title)

        bullets_frame = QFrame(page)
        bullets_layout = QVBoxLayout(bullets_frame)
        bullets_layout.setContentsMargins(14, 10, 14, 10)
        bullets_layout.setSpacing(6)
        bullets_frame.setStyleSheet(f"""
            QFrame {{
                background-color: {self.theme_manager.tokens.bg_surface};
                border: 1px solid {self.theme_manager.tokens.border_default};
                border-radius: 6px;
            }}
            QLabel {{
                background-color: transparent;
                color: {self.theme_manager.tokens.text_primary};
            }}
        """)

        self.lbl_b_added = QLabel("• Resumen de canales que se agregarán.", bullets_frame)
        self.lbl_b_skipped = QLabel(f"• Canales existentes que se omitirán: {len(self.existing_codes)}", bullets_frame)
        self.lbl_b_uom = QLabel("• Conversiones de unidades configuradas.", bullets_frame)
        self.lbl_b_routes = QLabel("• Rutas físicas y asignaciones de índices.", bullets_frame)
        self.lbl_b_warnings = QLabel("• Advertencias aceptadas por el operador.", bullets_frame)

        for b in [self.lbl_b_added, self.lbl_b_skipped, self.lbl_b_uom, self.lbl_b_routes, self.lbl_b_warnings]:
            b.setStyleSheet("font-size: 12px;")
            bullets_layout.addWidget(b)

        layout.addWidget(bullets_frame)

        # Tabla de Resumen Final
        self.table_confirmation = QTableWidget(page)
        self.table_confirmation.setColumnCount(7)
        self.table_confirmation.setHorizontalHeaderLabels([
            "Código WITS0", "Origen Físico", "Mnemónico WITSML", "UOM", "Offset", "Rol de Índice", "Descripción"
        ])
        self.table_confirmation.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table_confirmation.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table_confirmation.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table_confirmation.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.table_confirmation.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.table_confirmation.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeToContents)
        self.table_confirmation.horizontalHeader().setSectionResizeMode(6, QHeaderView.Stretch)
        self.table_confirmation.setSelectionBehavior(QAbstractItemView.SelectRows)
        layout.addWidget(self.table_confirmation, 1)

        return page

    def _sync_current_table_to_cache(self):
        """Almacena en memoria intermedia los datos configurados de los canales."""
        if not getattr(self, "table_selection", None):
            return
        for r in range(self.table_selection.rowCount()):
            chk = self.table_selection.item(r, 0)
            if not chk:
                continue
            code = self.table_selection.item(r, 1).text().strip()
            mnem = self.table_selection.item(r, 2).text().strip()
            uom = self.table_selection.item(r, 3).text().strip()
            src = self.table_selection.item(r, 4).text().strip()
            role_text = self.table_selection.item(r, 5).text().strip()
            offset_text = self.table_selection.item(r, 6).text().strip().replace("Δ", "").strip()
            desc = self.table_selection.item(r, 7).text().strip()

            try:
                offset_val = float(offset_text)
            except ValueError:
                offset_val = 0.0

            curr_cache = self._selected_candidate_cache.get(code, {})
            base_uom = curr_cache.get("base_uom", uom)

            role = curr_cache.get("index_role", "none")
            if "Profundidad" in role_text:
                role = "depth"
            elif "Tiempo" in role_text:
                role = "time"

            entry_data = {
                "logical_code": code,
                "witsml_mnemonic": mnem,
                "source_raw_code": src if src and src != "-" else None,
                "base_uom": base_uom,
                "configured_uom": uom,
                "offset": offset_val,
                "index_role": role,
                "description": desc,
                "is_live": (code in self.live_signals)
            }

            if chk.checkState() == Qt.Checked:
                self._selected_candidate_cache[code] = entry_data
            else:
                if self._current_mode != "indices":
                    self._selected_candidate_cache.pop(code, None)

    def _on_card_mode_selected(self, key: str):
        self._sync_current_table_to_cache()
        self._current_mode = key
        for k, card in self._cards.items():
            card.set_selected(k == key)

        if self.cmb_template_profile:
            self.cmb_template_profile.setVisible(key == "templates")

        # Mostrar panel de herramientas de índices solo en modo 'indices'
        if hasattr(self, 'indices_tools_frame'):
            self.indices_tools_frame.setVisible(key == "indices")

        self._refresh_selection_table()

    def _refresh_selection_table(self):
        """Puebla las filas del Paso 1 con distintivos vectoriales y herramientas."""
        if not getattr(self, "table_selection", None):
            return

        self._sync_current_table_to_cache()
        self.table_selection.blockSignals(True)
        self.table_selection.setRowCount(0)

        items = []
        skip_existing = self.chk_skip_existing.isChecked() if self.chk_skip_existing else True

        if self._current_mode == "templates":
            prof_key = self.cmb_template_profile.currentData() if self.cmb_template_profile else None
            if not prof_key and self.cmb_template_profile and self.cmb_template_profile.count() > 0:
                prof_key = self.cmb_template_profile.itemData(0) or self.cmb_template_profile.itemText(0)

            channels_data = SERVICE_PROFILE_TEMPLATES.get(str(prof_key), [])
            for raw_ch in channels_data:
                if isinstance(raw_ch, (tuple, list)) and len(raw_ch) >= 4:
                    code, mnem, uom, desc = raw_ch[0], raw_ch[1], raw_ch[2], raw_ch[3]
                    src = ""
                elif isinstance(raw_ch, dict):
                    code = raw_ch.get("wits0_code", raw_ch.get("code", ""))
                    mnem = raw_ch.get("mnemonic", "")
                    uom = raw_ch.get("uom", "")
                    desc = raw_ch.get("desc", raw_ch.get("description", ""))
                    src = raw_ch.get("source_raw", "")
                else:
                    continue

                code_norm = str(code).strip().zfill(4)
                if skip_existing and code_norm in self.existing_codes:
                    continue

                cached = self._selected_candidate_cache.get(code_norm, {})
                items.append({
                    "code": code_norm,
                    "source": cached.get("source_raw_code", src),
                    "mnemonic": cached.get("witsml_mnemonic", str(mnem)),
                    "base_uom": cached.get("base_uom", str(uom)),
                    "uom": cached.get("configured_uom", str(uom)),
                    "offset": cached.get("offset", 0.0),
                    "index_role": cached.get("index_role", "none"),
                    "desc": cached.get("description", str(desc))
                })

        elif self._current_mode == "live":
            for code, val in self.live_signals.items():
                c_norm = str(code).strip().zfill(4)
                if skip_existing and c_norm in self.existing_codes:
                    continue
                meta = resolve_wits_metadata(c_norm)
                cached = self._selected_candidate_cache.get(c_norm, {})
                items.append({
                    "code": c_norm,
                    "source": cached.get("source_raw_code", ""),
                    "mnemonic": cached.get("witsml_mnemonic", meta.get("mnemonic", c_norm)),
                    "base_uom": cached.get("base_uom", meta.get("uom", "")),
                    "uom": cached.get("configured_uom", meta.get("uom", "")),
                    "offset": cached.get("offset", 0.0),
                    "index_role": cached.get("index_role", "none"),
                    "desc": cached.get("description", meta.get("description", "Señal viva"))
                })

        elif self._current_mode == "indices":
            for code_norm, entry in self._selected_candidate_cache.items():
                items.append({
                    "code": code_norm,
                    "source": entry.get("source_raw_code") or "",
                    "mnemonic": entry.get("witsml_mnemonic", ""),
                    "base_uom": entry.get("base_uom", ""),
                    "uom": entry.get("configured_uom", ""),
                    "offset": entry.get("offset", 0.0),
                    "index_role": entry.get("index_role", "none"),
                    "desc": entry.get("description", "")
                })

        else:  # Catálogo Maestro
            for code, meta in sorted(DEFAULT_WITS0_CATALOG.items()):
                c_norm = str(code).strip().zfill(4)
                if skip_existing and c_norm in self.existing_codes:
                    continue
                if isinstance(meta, dict):
                    mnem = meta.get("mnemonic", c_norm)
                    uom = meta.get("uom", "")
                    desc = meta.get("description", "")
                elif isinstance(meta, (tuple, list)):
                    mnem = meta[0] if len(meta) > 0 else c_norm
                    uom = meta[1] if len(meta) > 1 else ""
                    desc = meta[2] if len(meta) > 2 else ""
                else:
                    mnem, uom, desc = c_norm, "", ""

                cached = self._selected_candidate_cache.get(c_norm, {})
                items.append({
                    "code": c_norm,
                    "source": cached.get("source_raw_code", ""),
                    "mnemonic": cached.get("witsml_mnemonic", str(mnem)),
                    "base_uom": cached.get("base_uom", str(uom)),
                    "uom": cached.get("configured_uom", str(uom)),
                    "offset": cached.get("offset", 0.0),
                    "index_role": cached.get("index_role", "none"),
                    "desc": cached.get("description", str(desc))
                })

        self.table_selection.setRowCount(len(items))
        tok = self.theme_manager.tokens

        for row, it in enumerate(items):
            code_str = it["code"]
            is_checked = (code_str in self._selected_candidate_cache) or (self._current_mode == "indices")

            # 0: Checkbox
            chk = QTableWidgetItem()
            chk.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
            chk.setCheckState(Qt.Checked if is_checked else Qt.Unchecked)
            self.table_selection.setItem(row, 0, chk)

            # 1: Código WITS0
            c_code = QTableWidgetItem(f" {code_str}")
            c_code.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            live_val = self.live_signals.get(code_str)

            if live_val is not None:
                c_code.setIcon(IconProvider.get_icon(AppIcon.SIGNAL_STREAM, color=tok.semantic_success))
                c_code.setToolTip(f"Telemetría activa en buffer: {live_val:.2f} {it['base_uom']}")
            else:
                c_code.setIcon(IconProvider.get_icon(getattr(AppIcon, "CHANNEL_STANDARD", "fa5s.hashtag"), color=tok.text_disabled))
                c_code.setToolTip(f"Canal estándar WITS0: {code_str}")
            self.table_selection.setItem(row, 1, c_code)

            # 2: Mnemónico
            c_mnem = QTableWidgetItem(it["mnemonic"])
            self.table_selection.setItem(row, 2, c_mnem)

            # 3: UOM
            c_uom = QTableWidgetItem(it["uom"])
            is_converted = (it["uom"] != it["base_uom"]) and bool(it["base_uom"])
            if is_converted:
                c_uom.setIcon(IconProvider.get_icon(AppIcon.SETTINGS, color=tok.semantic_warning))
                c_uom.setForeground(QColor(tok.semantic_warning))
                factor = convert_value(1.0, it["base_uom"], it["uom"]) or 1.0
                c_uom.setToolTip(
                    f"Conversión de Unidad Activa:\n"
                    f"• Base (Sensor): {it['base_uom']}\n"
                    f"• Destino: {it['uom']}\n"
                    f"• Factor: ×{factor:.6g}\n"
                    f"Fórmula: V_final = (V_raw + Offset) × Factor"
                )
            else:
                c_uom.setToolTip(f"Unidad nativa del sensor: {it['uom']}")
            self.table_selection.setItem(row, 3, c_uom)

            # 4: Origen Físico
            src_str = it["source"] or "-"
            c_src = QTableWidgetItem(src_str)
            c_src.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            if src_str != "-":
                c_src.setIcon(IconProvider.get_icon(AppIcon.REROUTED_CHANNEL, color=tok.semantic_warning))
                c_src.setForeground(QColor(tok.semantic_warning))
                c_src.setToolTip(f"Re-enrutamiento físico: Adquiere telemetría desde el sensor {src_str}")
            else:
                c_src.setToolTip("Adquisición física nativa directa (sin re-enrutamiento)")
            self.table_selection.setItem(row, 4, c_src)

            # 5: Rol de Índice
            role_val = it.get("index_role", "none")
            c_role = QTableWidgetItem()
            c_role.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)

            if role_val == "depth":
                c_role.setText("Profundidad Maestro")
                c_role.setIcon(IconProvider.get_icon(AppIcon.INDEX_DEPTH, color=tok.semantic_success))
                c_role.setForeground(QColor(tok.semantic_success))
                c_role.setToolTip("Designado como Índice de Profundidad Maestro para logs indexados en profundidad.")
            elif role_val == "time":
                c_role.setText("Tiempo Maestro")
                c_role.setIcon(IconProvider.get_icon(AppIcon.INDEX_TIME, color=tok.semantic_info))
                c_role.setForeground(QColor(tok.semantic_info))
                c_role.setToolTip("Designado como Índice de Tiempo Maestro para logs indexados temporalmente.")
            else:
                c_role.setText("-")
                c_role.setForeground(QColor(tok.text_secondary))
                c_role.setToolTip("Curva estándar sin rol de índice maestro.")
            self.table_selection.setItem(row, 5, c_role)

            # 6: Offset de Calibración
            off_val = float(it["offset"])
            sign_str = "+" if off_val > 0 else ""
            txt_offset = f"{sign_str}{off_val:.3f}" if abs(off_val) > 1e-6 else "0.000"
            c_offset = QTableWidgetItem(txt_offset)
            c_offset.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            if abs(off_val) > 1e-6:
                c_offset.setForeground(QColor(tok.semantic_warning))
                c_offset.setToolTip(f"Calibración de Sensor: Offset de {sign_str}{off_val:.3f} {it['base_uom']} sumado antes de convertir.")
            else:
                c_offset.setToolTip("Sin offset de calibración (Offset = 0.000)")
            self.table_selection.setItem(row, 6, c_offset)

            # 7: Descripción
            c_desc = QTableWidgetItem(it["desc"])
            self.table_selection.setItem(row, 7, c_desc)

            # 8: Botonera de Acciones In-situ
            actions_widget = QWidget(self.table_selection)
            actions_layout = QHBoxLayout(actions_widget)
            actions_layout.setContentsMargins(2, 2, 2, 2)
            actions_layout.setSpacing(4)

            # Botón Re-enrutamiento
            btn_route = QPushButton(actions_widget)
            btn_route.setIcon(IconProvider.get_icon(AppIcon.REROUTED_CHANNEL, color=tok.border_focus))
            btn_route.setToolTip("Configurar Origen Físico (Re-enrutamiento)")
            btn_route.setFixedSize(22, 22)
            btn_route.clicked.connect(lambda _, r=row: self._on_configure_routing(r))
            actions_layout.addWidget(btn_route)

            # Botón Offset
            btn_offset = QPushButton(actions_widget)
            btn_offset.setIcon(IconProvider.get_icon(getattr(AppIcon, "TOOLS_MENU", AppIcon.SETTINGS), color=tok.text_secondary))
            btn_offset.setToolTip("Calibrar Offset de Desfase")
            btn_offset.setFixedSize(22, 22)
            btn_offset.clicked.connect(lambda _, r=row: self._on_configure_offset(r))
            actions_layout.addWidget(btn_offset)

            # Botón Conversión UOM
            btn_uom = QPushButton(actions_widget)
            btn_uom.setIcon(IconProvider.get_icon(AppIcon.SETTINGS, color=tok.border_focus))
            btn_uom.setToolTip("Conversión Dimensional de Unidad (UOM)")
            btn_uom.setFixedSize(22, 22)
            btn_uom.clicked.connect(lambda _, r=row: self._on_configure_uom(r))
            actions_layout.addWidget(btn_uom)

            self.table_selection.setCellWidget(row, 8, actions_widget)

        self.table_selection.blockSignals(False)
        self._update_indices_quick_combos()
        self._update_selection_counter()

    def _update_indices_quick_combos(self):
        """Puebla los desplegables del panel de herramientas de índices."""
        if not hasattr(self, 'cmb_depth_quick') or not hasattr(self, 'cmb_time_quick'):
            return

        self.cmb_depth_quick.blockSignals(True)
        self.cmb_time_quick.blockSignals(True)

        self.cmb_depth_quick.clear()
        self.cmb_time_quick.clear()

        self.cmb_depth_quick.addItem("Ninguno", "")
        self.cmb_time_quick.addItem("Ninguno", "")

        curr_depth = ""
        curr_time = ""

        for code, entry in self._selected_candidate_cache.items():
            label = f"{code} - {entry['witsml_mnemonic']}"
            self.cmb_depth_quick.addItem(label, code)
            self.cmb_time_quick.addItem(label, code)

            if entry.get("index_role") == "depth":
                curr_depth = code
            elif entry.get("index_role") == "time":
                curr_time = code

        # Pre-seleccionar
        if curr_depth:
            idx_d = self.cmb_depth_quick.findData(curr_depth)
            if idx_d >= 0:
                self.cmb_depth_quick.setCurrentIndex(idx_d)
        else:
            self.cmb_depth_quick.setCurrentIndex(0)

        if curr_time:
            idx_t = self.cmb_time_quick.findData(curr_time)
            if idx_t >= 0:
                self.cmb_time_quick.setCurrentIndex(idx_t)
        else:
            self.cmb_time_quick.setCurrentIndex(0)

        self.cmb_depth_quick.blockSignals(False)
        self.cmb_time_quick.blockSignals(False)

        # Actualizar badges del panel de herramientas
        tok = self.theme_manager.tokens
        if curr_depth:
            d_mnem = self._selected_candidate_cache[curr_depth].get("witsml_mnemonic", "")
            self.lbl_badge_depth_quick.setText(f"Profundidad: {curr_depth} [{d_mnem}]")
            self.lbl_badge_depth_quick.setStyleSheet(f"color: {tok.semantic_success}; font-weight: bold; font-size: 11px;")
        else:
            self.lbl_badge_depth_quick.setText("Profundidad: Sin asignar")
            self.lbl_badge_depth_quick.setStyleSheet(f"color: {tok.text_secondary}; font-weight: bold; font-size: 11px;")

        if curr_time:
            t_mnem = self._selected_candidate_cache[curr_time].get("witsml_mnemonic", "")
            self.lbl_badge_time_quick.setText(f"Tiempo: {curr_time} [{t_mnem}]")
            self.lbl_badge_time_quick.setStyleSheet(f"color: {tok.semantic_info}; font-weight: bold; font-size: 11px;")
        else:
            self.lbl_badge_time_quick.setText("Tiempo: Sin asignar")
            self.lbl_badge_time_quick.setStyleSheet(f"color: {tok.text_secondary}; font-weight: bold; font-size: 11px;")

    def _on_quick_depth_changed(self):
        """Maneja el cambio del desplegable rápido de profundidad."""
        target_code = self.cmb_depth_quick.currentData()
        for code, entry in self._selected_candidate_cache.items():
            if code == target_code:
                entry["index_role"] = "depth"
            elif entry.get("index_role") == "depth":
                entry["index_role"] = "none"

        self._refresh_selection_table()

    def _on_quick_time_changed(self):
        """Maneja el cambio del desplegable rápido de tiempo con unicidad estricta."""
        target_code = self.cmb_time_quick.currentData()
        for code, entry in self._selected_candidate_cache.items():
            if code == target_code:
                entry["index_role"] = "time"
            elif entry.get("index_role") == "time":
                entry["index_role"] = "none"

        self._refresh_selection_table()

    def _on_mark_selected_as_depth(self):
        """Fija la curva de la fila seleccionada como Índice de Profundidad Maestro."""
        curr_row = self.table_selection.currentRow()
        if curr_row < 0:
            QMessageBox.information(self, "Atención", "Seleccione una fila en la tabla para asignarle el rol de Profundidad.")
            return

        code_item = self.table_selection.item(curr_row, 1)
        if not code_item:
            return
        code = code_item.text().strip()

        if code in self._selected_candidate_cache:
            for c, entry in self._selected_candidate_cache.items():
                if entry.get("index_role") == "depth":
                    entry["index_role"] = "none"
            self._selected_candidate_cache[code]["index_role"] = "depth"
            self._refresh_selection_table()

    def _on_mark_selected_as_time(self):
        """Fija la curva de la fila seleccionada como Índice de Tiempo Maestro (unicidad estricta)."""
        curr_row = self.table_selection.currentRow()
        if curr_row < 0:
            QMessageBox.information(self, "Atención", "Seleccione una fila en la tabla para asignarle el rol de Tiempo.")
            return

        code_item = self.table_selection.item(curr_row, 1)
        if not code_item:
            return
        code = code_item.text().strip()

        if code in self._selected_candidate_cache:
            for c, entry in self._selected_candidate_cache.items():
                if entry.get("index_role") == "time":
                    entry["index_role"] = "none"
            self._selected_candidate_cache[code]["index_role"] = "time"
            self._refresh_selection_table()

    def _on_clear_selected_index(self):
        """Remueve cualquier rol de índice asignado a la fila activa."""
        curr_row = self.table_selection.currentRow()
        if curr_row < 0:
            return

        code_item = self.table_selection.item(curr_row, 1)
        if not code_item:
            return
        code = code_item.text().strip()

        if code in self._selected_candidate_cache:
            self._selected_candidate_cache[code]["index_role"] = "none"
            self._refresh_selection_table()

    def _on_configure_routing(self, row: int):
        """Abre RoutingConfigDialog con detección directa de señales vivas y validación anti-bucles."""
        if not self._module_active(SystemModule.ADVANCED_ROUTING):
            self._warn_module_required(
                SystemModule.ADVANCED_ROUTING,
                "Configurar re-enrutamiento físico",
            )
            return
        code_item = self.table_selection.item(row, 1)
        mnem_item = self.table_selection.item(row, 2)
        src_item = self.table_selection.item(row, 4)
        if not code_item or not src_item:
            return

        target_code = code_item.text().strip().split()[0]
        curr_src = src_item.text().strip()
        if curr_src == "-":
            curr_src = ""

        mnem_str = mnem_item.text().strip() if mnem_item else ""

        active_dict = dict(self.live_signals)
        parent_panel = self.parent()
        if hasattr(parent_panel, 'telemetry_buffer') and hasattr(parent_panel.telemetry_buffer, 'get_all_active_signals'):
            active_dict.update(parent_panel.telemetry_buffer.get_all_active_signals() or {})

        existing_sources: List[str] = []
        for r in range(self.table_selection.rowCount()):
            if r != row:
                s_it = self.table_selection.item(r, 4)
                c_it = self.table_selection.item(r, 1)
                if s_it and s_it.text().strip() and s_it.text().strip() != "-":
                    existing_sources.append(s_it.text().strip())
                elif c_it and c_it.text().strip():
                    existing_sources.append(c_it.text().strip().split()[0])

        dlg = RoutingConfigDialog(
            target_code=target_code,
            current_source=curr_src,
            mnemonic=mnem_str,
            parent=self,
            active_channels=active_dict,
            existing_tab_sources=existing_sources
        )

        if dlg.exec():
            new_source = dlg.get_selected_source()
            if new_source and new_source == target_code:
                new_source = ""

            src_val = new_source or "-"
            src_item.setText(src_val)
            tok = self.theme_manager.tokens

            if src_val != "-":
                src_item.setIcon(IconProvider.get_icon(AppIcon.REROUTED_CHANNEL, color=tok.semantic_warning))
                src_item.setForeground(QColor(tok.semantic_warning))
                src_item.setToolTip(f"Re-enrutamiento físico: Adquiere telemetría desde el sensor {src_val}")
            else:
                src_item.setIcon(IconProvider.get_icon(getattr(AppIcon, "CHANNEL_STANDARD", "fa5s.hashtag"), color=tok.text_disabled))
                src_item.setForeground(QColor(tok.text_primary))
                src_item.setToolTip("Adquisición física nativa directa (sin re-enrutamiento)")

            self._sync_current_table_to_cache()

    def _on_configure_offset(self, row: int):
        """Permite calibrar el offset sumado en la unidad base del sensor."""
        code_item = self.table_selection.item(row, 1)
        uom_item = self.table_selection.item(row, 3)
        off_item = self.table_selection.item(row, 6)
        if not code_item or not off_item:
            return

        code = code_item.text().strip()
        curr_offset_text = off_item.text().replace("+", "").strip()
        try:
            curr_offset = float(curr_offset_text)
        except ValueError:
            curr_offset = 0.0

        uom = uom_item.text().strip() if uom_item else ""
        val, ok = QInputDialog.getDouble(
            self,
            f"Calibración de Sensor - Canal {code}",
            f"Ingrese el valor del Offset a sumar al sensor ({uom}):\n(Precedencia: V_final = convert(V_raw + Offset))",
            curr_offset,
            -1000000.0,
            1000000.0,
            3
        )
        if ok:
            sign_str = "+" if val > 0 else ""
            off_item.setText(f"{sign_str}{val:.3f}" if abs(val) > 1e-6 else "0.000")
            tok = self.theme_manager.tokens
            if abs(val) > 1e-6:
                off_item.setForeground(QColor(tok.semantic_warning))
                off_item.setToolTip(f"Offset de calibración: {sign_str}{val:.3f} {uom} sumado antes de convertir.")
            else:
                off_item.setForeground(QColor(tok.text_primary))
                off_item.setToolTip("Sin offset de calibración (Offset = 0.000)")
            self._sync_current_table_to_cache()

    def _on_configure_uom(self, row: int):
        """Abre UomConversionDialog y actualiza la unidad convertida y tooltips."""
        if not self._module_active(SystemModule.UOM_CONVERSION):
            self._warn_module_required(
                SystemModule.UOM_CONVERSION,
                "Configurar conversión dimensional",
            )
            return
        code_item = self.table_selection.item(row, 1)
        uom_item = self.table_selection.item(row, 3)
        if not code_item or not uom_item:
            return

        code = code_item.text().strip()
        curr_uom = uom_item.text().strip()

        meta = resolve_wits_metadata(code)
        base_uom = self._selected_candidate_cache.get(code, {}).get("base_uom", meta.get("uom", curr_uom))

        dlg = UomConversionDialog(
            base_uom=base_uom,
            target_uom=curr_uom,
            mnemonic=meta.get("mnemonic", code),
            parent=self
        )
        if dlg.exec():
            res = dlg.get_conversion_result()
            target_uom = res.get("target_uom", curr_uom)
            uom_item.setText(target_uom)
            tok = self.theme_manager.tokens

            if target_uom != base_uom:
                uom_item.setIcon(IconProvider.get_icon(AppIcon.SETTINGS, color=tok.semantic_warning))
                uom_item.setForeground(QColor(tok.semantic_warning))
                factor = res.get("factor", 1.0)
                uom_item.setToolTip(
                    f"Conversión de Unidad Activa:\n"
                    f"• Base (Sensor): {base_uom}\n"
                    f"• Destino: {target_uom}\n"
                    f"• Factor: ×{factor:.6g}\n"
                    f"Fórmula: V_final = (V_raw + Offset) × Factor"
                )
            else:
                uom_item.setIcon(IconProvider.get_icon(getattr(AppIcon, "CHANNEL_STANDARD", "fa5s.hashtag"), color=tok.text_disabled))
                uom_item.setForeground(QColor(tok.text_primary))
                uom_item.setToolTip(f"Unidad nativa del sensor: {target_uom}")

            if code in self._selected_candidate_cache:
                self._selected_candidate_cache[code]["configured_uom"] = target_uom
                self._selected_candidate_cache[code]["base_uom"] = base_uom
            self._sync_current_table_to_cache()

    def _select_all_rows(self):
        if not self.table_selection:
            return
        self.table_selection.blockSignals(True)
        for r in range(self.table_selection.rowCount()):
            if not self.table_selection.isRowHidden(r):
                it = self.table_selection.item(r, 0)
                if it:
                    it.setCheckState(Qt.Checked)
        self.table_selection.blockSignals(False)
        self._sync_current_table_to_cache()
        self._update_indices_quick_combos()
        self._update_selection_counter()

    def _deselect_all_rows(self):
        if not self.table_selection:
            return
        self.table_selection.blockSignals(True)
        for r in range(self.table_selection.rowCount()):
            it = self.table_selection.item(r, 0)
            if it:
                it.setCheckState(Qt.Unchecked)
        self.table_selection.blockSignals(False)
        self._selected_candidate_cache.clear()
        self._update_indices_quick_combos()
        self._update_selection_counter()

    def _on_item_changed(self, item: QTableWidgetItem):
        if item.column() == 0:
            self._sync_current_table_to_cache()
            self._update_indices_quick_combos()
            self._update_selection_counter()

    def _update_selection_counter(self):
        count = len(self._selected_candidate_cache)
        if self.lbl_nav_info:
            if self._current_mode == "indices" and count == 0:
                self.lbl_nav_info.setText("No hay canales seleccionados. Marque curvas en Plantillas, En Vivo o Catálogo.")
            else:
                self.lbl_nav_info.setText(f"Canales seleccionados para validación: {count}")

        if self.btn_next:
            self.btn_next.setEnabled(count > 0 or self._current_step > 0)

    def _on_search_text_changed(self, text: str):
        if not self.table_selection:
            return
        query = text.strip().lower()
        for r in range(self.table_selection.rowCount()):
            c_code = self.table_selection.item(r, 1).text().lower() if self.table_selection.item(r, 1) else ""
            c_mnem = self.table_selection.item(r, 2).text().lower() if self.table_selection.item(r, 2) else ""
            c_desc = self.table_selection.item(r, 7).text().lower() if self.table_selection.item(r, 7) else ""
            match = (query in c_code) or (query in c_mnem) or (query in c_desc)
            self.table_selection.setRowHidden(r, not match)

    def _goto_next_step(self):
        if self._current_step == 0:
            self._sync_current_table_to_cache()
            self._active_candidates = []
            for code, data in self._selected_candidate_cache.items():
                r_val = data.get("index_role", "none")
                role_enum = IndexRole.DEPTH if r_val == "depth" else (IndexRole.TIME if r_val == "time" else IndexRole.NONE)

                self._active_candidates.append(WizardChannelCandidate(
                    logical_code=code,
                    witsml_mnemonic=data["witsml_mnemonic"],
                    source_raw_code=data["source_raw_code"],
                    source_uom=data["base_uom"],
                    configured_uom=data["configured_uom"],
                    description=data["description"],
                    index_role=role_enum,
                    is_live=data["is_live"]
                ))

            if not self._active_candidates:
                QMessageBox.warning(self, "Atención", "Debe seleccionar al menos un canal para continuar.")
                return

            self._populate_step2()
            self._current_step = 1
            self.btn_next.setText("Continuar a Confirmación")
            self.btn_next.setIcon(IconProvider.get_icon(getattr(AppIcon, "ARROW_RIGHT", "fa5s.arrow-right"), color="#FFFFFF"))
        elif self._current_step == 1:
            report = validate_mapping_candidates(self._active_candidates, existing_tab_codes=self.existing_codes)
            if report.blocking_count > 0:
                QMessageBox.critical(self, "Error Bloqueante", "Resuelva los errores obligatorios antes de confirmar.")
                return
            self._populate_step3()
            self._current_step = 2
            self.btn_next.setText("Aplicar Canales a la Pestaña")
            self.btn_next.setIcon(IconProvider.get_icon(AppIcon.ACTION_SAVE, color="#FFFFFF"))
        elif self._current_step == 2:
            self._build_final_channels()
            super().accept()
            return

        self.stack.setCurrentIndex(self._current_step)
        self._update_step_chips()
        self.btn_prev.setEnabled(self._current_step > 0)

    def _goto_prev_step(self):
        if self._current_step > 0:
            self._current_step -= 1
            self.stack.setCurrentIndex(self._current_step)
            self._update_step_chips()
            self.btn_prev.setEnabled(self._current_step > 0)
            if self._current_step == 0:
                self.btn_next.setText("Continuar a Validación")
                self.btn_next.setIcon(IconProvider.get_icon(getattr(AppIcon, "ARROW_RIGHT", "fa5s.arrow-right"), color="#FFFFFF"))
            else:
                self.btn_next.setText("Continuar a Confirmación")
                self.btn_next.setIcon(IconProvider.get_icon(getattr(AppIcon, "ARROW_RIGHT", "fa5s.arrow-right"), color="#FFFFFF"))

    def _update_step_chips(self):
        tok = self.theme_manager.tokens
        chips = [self.chip_step1, self.chip_step2, self.chip_step3]
        for idx, chip in enumerate(chips):
            if idx == self._current_step:
                chip.setStyleSheet(f"""
                    QLabel {{
                        background-color: {tok.accent_primary};
                        color: #FFFFFF;
                        font-weight: bold;
                        border-radius: 13px;
                        padding: 4px 14px;
                    }}
                """)
            elif idx < self._current_step:
                chip.setStyleSheet(f"""
                    QLabel {{
                        background-color: {tok.bg_surface};
                        color: {tok.semantic_success};
                        font-weight: 600;
                        border: 1px solid {tok.semantic_success};
                        border-radius: 13px;
                        padding: 4px 14px;
                    }}
                """)
            else:
                chip.setStyleSheet(f"""
                    QLabel {{
                        background-color: {tok.bg_elevated};
                        color: {tok.text_disabled};
                        font-weight: normal;
                        border-radius: 13px;
                        padding: 4px 14px;
                    }}
                """)

    def _populate_step2(self):
        """Paso 2: Validación pura con Compatible, Revisión requerida y Error bloqueante."""
        report = validate_mapping_candidates(self._active_candidates, existing_tab_codes=self.existing_codes)
        tok = self.theme_manager.tokens

        self.cmb_depth_index.clear()
        self.cmb_time_index.clear()
        self.cmb_depth_index.addItem("Ninguno", "")
        self.cmb_time_index.addItem("Ninguno", "")

        curr_d = ""
        curr_t = ""

        for c in self._active_candidates:
            lbl = f"{c.logical_code} - {c.witsml_mnemonic} ({c.description})"
            self.cmb_depth_index.addItem(lbl, c.logical_code)
            self.cmb_time_index.addItem(lbl, c.logical_code)

            if c.index_role == IndexRole.DEPTH:
                curr_d = c.logical_code
            elif c.index_role == IndexRole.TIME:
                curr_t = c.logical_code

        # Sincronización automática de roles si ya fueron asignados en el Paso 1
        if curr_d:
            idx = self.cmb_depth_index.findData(curr_d)
            if idx >= 0:
                self.cmb_depth_index.setCurrentIndex(idx)

        if curr_t:
            idx = self.cmb_time_index.findData(curr_t)
            if idx >= 0:
                self.cmb_time_index.setCurrentIndex(idx)

        self.table_findings.setRowCount(len(report.findings))
        for r, f in enumerate(report.findings):
            it_sev = QTableWidgetItem(f.severity.value.upper())
            it_sev.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            if f.severity == ValidationSeverity.BLOCKING:
                it_sev.setForeground(QColor(tok.semantic_error))
            elif f.severity == ValidationSeverity.WARNING:
                it_sev.setForeground(QColor(tok.semantic_warning))
            else:
                it_sev.setForeground(QColor(tok.semantic_success))

            it_code = QTableWidgetItem(f.channel_code)
            it_code.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)

            it_msg = QTableWidgetItem(f.message)
            it_msg.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)

            it_act = QTableWidgetItem(f.suggested_action or "-")
            it_act.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)

            self.table_findings.setItem(r, 0, it_sev)
            self.table_findings.setItem(r, 1, it_code)
            self.table_findings.setItem(r, 2, it_msg)
            self.table_findings.setItem(r, 3, it_act)

        self.btn_next.setEnabled(report.blocking_count == 0)

    def _populate_step3(self):
        """Paso 3: Confirmación con viñetas y tabla de auditoría previa."""
        depth_code = self.cmb_depth_index.currentData()
        time_code = self.cmb_time_index.currentData()

        updated = []
        for c in self._active_candidates:
            role = IndexRole.NONE
            if c.logical_code == depth_code:
                role = IndexRole.DEPTH
            elif c.logical_code == time_code:
                role = IndexRole.TIME

            updated.append(WizardChannelCandidate(
                logical_code=c.logical_code,
                witsml_mnemonic=c.witsml_mnemonic,
                source_raw_code=c.source_raw_code,
                source_uom=c.source_uom,
                configured_uom=c.configured_uom,
                description=c.description,
                index_role=role,
                is_live=c.is_live
            ))
        self._active_candidates = updated

        self.lbl_b_added.setText(f"• Resumen de canales que se agregarán: {len(self._active_candidates)}")
        self.lbl_b_skipped.setText(f"• Canales existentes que se omitirán: {len(self.existing_codes)}")

        self.table_confirmation.setRowCount(len(self._active_candidates))
        tok = self.theme_manager.tokens

        for r, c in enumerate(self._active_candidates):
            c_code = QTableWidgetItem(c.logical_code)
            c_code.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)

            c_src = QTableWidgetItem(c.source_raw_code or "-")
            c_src.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)

            c_mnem = QTableWidgetItem(c.witsml_mnemonic)
            c_mnem.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)

            c_uom = QTableWidgetItem(c.configured_uom)
            c_uom.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)

            offset_val = self._selected_candidate_cache.get(c.logical_code, {}).get("offset", 0.0)
            sign_str = "+" if offset_val > 0 else ""
            txt_off = f"{sign_str}{offset_val:.3f}" if abs(offset_val) > 1e-6 else "0.000"
            c_off = QTableWidgetItem(txt_off)
            c_off.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            if abs(offset_val) > 1e-6:
                c_off.setForeground(QColor(tok.semantic_warning))

            role_str = "Ninguno"
            if c.index_role == IndexRole.DEPTH:
                role_str = "Profundidad Maestro"
            elif c.index_role == IndexRole.TIME:
                role_str = "Tiempo Maestro"

            c_role = QTableWidgetItem(role_str)
            c_role.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            if c.index_role == IndexRole.DEPTH:
                c_role.setForeground(QColor(tok.semantic_success))
            elif c.index_role == IndexRole.TIME:
                c_role.setForeground(QColor(tok.semantic_info))

            c_desc = QTableWidgetItem(c.description)
            c_desc.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)

            self.table_confirmation.setItem(r, 0, c_code)
            self.table_confirmation.setItem(r, 1, c_src)
            self.table_confirmation.setItem(r, 2, c_mnem)
            self.table_confirmation.setItem(r, 3, c_uom)
            self.table_confirmation.setItem(r, 4, c_off)
            self.table_confirmation.setItem(r, 5, c_role)
            self.table_confirmation.setItem(r, 6, c_desc)

    def _build_final_channels(self):
        """Genera el diccionario de datos compatible con todas las variantes de MappingsPanel."""
        self._selected_channels = []
        for c in self._active_candidates:
            offset_val = self._selected_candidate_cache.get(c.logical_code, {}).get("offset", 0.0)
            self._selected_channels.append({
                "code": c.logical_code,
                "wits0_code": c.logical_code,
                "raw_mnemonic": c.logical_code,
                "source_raw": c.source_raw_code or "",
                "source_raw_mnemonic": c.source_raw_code or None,
                "mnemonic": c.witsml_mnemonic,
                "witsml_channel": c.witsml_mnemonic,
                "base_uom": c.source_uom,
                "uom": c.configured_uom,
                "offset": offset_val,
                "desc": c.description,
                "description": c.description,
                "index_role": "depth" if c.index_role == IndexRole.DEPTH else ("time" if c.index_role == IndexRole.TIME else "none"),
                "is_depth_index": (c.index_role == IndexRole.DEPTH),
                "is_time_index": (c.index_role == IndexRole.TIME)
            })

    def get_selected_channels(self) -> List[Dict[str, Any]]:
        return self._selected_channels

    def _apply_dialog_theme(self, tokens: Optional[ThemeTokens] = None, *args, **kwargs):
        tok = tokens or getattr(self, "_tokens", None) or self.theme_manager.tokens
        if not tok:
            return

        super()._apply_dialog_theme(tok)

        self.setStyleSheet(f"""
            QDialog {{
                background-color: {tok.bg_canvas};
                color: {tok.text_primary};
            }}
            QWidget#content_widget {{
                background-color: {tok.bg_canvas};
            }}
            QFrame {{
                background-color: {tok.bg_surface};
            }}
            QLabel {{
                background-color: transparent;
                color: {tok.text_primary};
            }}
        """)

        for tbl in [
            getattr(self, "table_selection", None),
            getattr(self, "table_findings", None),
            getattr(self, "table_confirmation", None)
        ]:
            if tbl:
                tbl.setStyleSheet(f"""
                    QTableWidget {{
                        background-color: {tok.bg_surface};
                        alternate-background-color: {tok.bg_canvas};
                        color: {tok.text_primary};
                        border: 1px solid {tok.border_default};
                        gridline-color: {tok.border_muted};
                        selection-background-color: {tok.selection_bg};
                        selection-color: {tok.selection_fg};
                    }}
                    QHeaderView::section {{
                        background-color: {tok.bg_elevated};
                        color: {tok.text_secondary};
                        font-weight: bold;
                        border: 1px solid {tok.border_muted};
                        padding: 5px;
                    }}
                """)