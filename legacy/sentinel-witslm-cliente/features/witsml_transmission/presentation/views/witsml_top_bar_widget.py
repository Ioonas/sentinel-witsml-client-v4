"""
features/witsml_transmission/presentation/views/witsml_top_bar_widget.py
Barra superior de selección y gestión de entornos WITSML y origen de telemetría WITS0.
Totalmente compatible con WitsmlPanel (profile_selected, profile_changed, aliases CRUD).
"""
from typing import List, Dict, Any, Optional
from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QLabel, QComboBox, QPushButton
)
from PySide6.QtCore import Signal, Qt

from ui.styles.density import DensityManager, DensityMetrics
from ui.styles.icons import AppIcon
from ui.styles.icon_provider import IconProvider
from ui.styles.theme_manager import ThemeManager
from ui.styles.tokens import ThemeTokens
from shared.presentation.widgets.context_help_button import ContextHelpButton


class WitsmlTopBarWidget(QWidget):
    """Barra superior que coordina el perfil/entorno activo y la conexión de entrada WITS0."""

    # Señal canónica esperada por WitsmlPanel
    profile_selected = Signal(str)
    profile_changed = profile_selected  # Alias de compatibilidad

    # Señales CRUD de perfil
    save_profile_requested = Signal()
    save_requested = save_profile_requested

    new_profile_requested = Signal()
    new_requested = new_profile_requested

    delete_profile_requested = Signal()
    delete_requested = delete_profile_requested

    # Señales de conexión de datos origen
    connection_changed = Signal(int)
    connection_selected = connection_changed
    source_changed = connection_changed

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.theme_manager = ThemeManager()
        self._density_manager = DensityManager()
        self._tokens: ThemeTokens = self.theme_manager.tokens
        self._density: DensityMetrics = self._density_manager.metrics

        self._setup_ui()
        self._apply_theme(self._tokens)
        self.theme_manager.theme_changed.connect(self._apply_theme)
        self._density_manager.density_changed.connect(self.apply_density)

    def _setup_ui(self):
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(0, 4, 0, 4)
        self._layout.setSpacing(10)

        # 1. Selector de Entorno WITSML
        self.lbl_profile = QLabel("Perfil / Entorno:")
        self.lbl_profile.setStyleSheet("font-weight: bold;")
        self._layout.addWidget(self.lbl_profile)

        self.cbo_profiles = QComboBox()
        self.cbo_profiles.setMinimumWidth(200)
        self.cbo_profiles.currentIndexChanged.connect(self._on_profile_changed)
        self._layout.addWidget(self.cbo_profiles)

        # Botones de Acción de Perfil
        self.btn_save_profile = QPushButton(" Guardar")
        self.btn_save_profile.clicked.connect(self.save_profile_requested.emit)
        self._layout.addWidget(self.btn_save_profile)

        self.btn_new_profile = QPushButton(" Nuevo")
        self.btn_new_profile.clicked.connect(self.new_profile_requested.emit)
        self._layout.addWidget(self.btn_new_profile)

        self.btn_del_profile = QPushButton()
        self.btn_del_profile.setToolTip("Eliminar entorno actual")
        self.btn_del_profile.clicked.connect(self.delete_profile_requested.emit)
        self._layout.addWidget(self.btn_del_profile)

        # Indicador de cambios sin guardar
        self.lbl_dirty = QLabel("* Modificado")
        self.lbl_dirty.setVisible(False)
        self._layout.addWidget(self.lbl_dirty)

        self._layout.addStretch()

        # 2. Selector de Origen de Datos WITS0
        self.lbl_source = QLabel("Origen WITS0:")
        self.lbl_source.setStyleSheet("font-weight: bold;")
        self._layout.addWidget(self.lbl_source)

        self.cbo_sources = QComboBox()
        self.cbo_sources.setMinimumWidth(220)
        self.cbo_sources.currentIndexChanged.connect(self._on_source_changed)
        self._layout.addWidget(self.cbo_sources)

        self.btn_help = ContextHelpButton("Mostrar ayuda de transmisión WITSML")
        self._layout.addWidget(self.btn_help)

        # ---------------------------------------------------------------------
        # Aliases de compatibilidad para llamadas directas
        # ---------------------------------------------------------------------
        self.cbo_connections = self.cbo_sources
        self.btn_save = self.btn_save_profile
        self.btn_new = self.btn_new_profile
        self.btn_delete = self.btn_del_profile
        self.btn_del = self.btn_del_profile

    # -------------------------------------------------------------------------
    # Métodos Públicos
    # -------------------------------------------------------------------------
    def get_current_profile_name(self) -> str:
        """Retorna el texto actual del perfil seleccionado."""
        return self.cbo_profiles.currentText().strip()

    def get_current_profile_id(self) -> Optional[int]:
        """Retorna el ID numérico del perfil seleccionado si está disponible en data."""
        data = self.cbo_profiles.currentData()
        if data is not None:
            try:
                return int(data)
            except (ValueError, TypeError):
                return None
        return None

    def get_current_connection_id(self) -> Optional[int]:
        """Retorna el ID de la conexión WITS0 seleccionada."""
        data = self.cbo_sources.currentData()
        if data is not None:
            try:
                return int(data)
            except (ValueError, TypeError):
                return None
        return None

    def populate_profiles(self, profiles: List[Any], current_profile: Optional[Any] = None):
        """Puebla el combo de perfiles admitiendo listas de dicts o de strings."""
        self.cbo_profiles.blockSignals(True)
        self.cbo_profiles.clear()
        selected_idx = 0

        for i, p in enumerate(profiles):
            if isinstance(p, dict):
                pid = p.get("id")
                name = str(p.get("name", f"Perfil #{pid}"))
                self.cbo_profiles.addItem(name, pid)
                if current_profile is not None and (current_profile == pid or str(current_profile) == name):
                    selected_idx = i
            else:
                name = str(p)
                self.cbo_profiles.addItem(name, name)
                if current_profile is not None and str(current_profile) == name:
                    selected_idx = i

        if self.cbo_profiles.count() > 0:
            self.cbo_profiles.setCurrentIndex(selected_idx)
        self.cbo_profiles.blockSignals(False)

    def populate_connections(self, connections: List[Dict[str, Any]], current_conn_id: Optional[int] = None):
        """Puebla el combo de conexiones WITS0 de origen."""
        self.cbo_sources.blockSignals(True)
        self.cbo_sources.clear()
        selected_idx = 0

        for i, c in enumerate(connections):
            cid = c.get("id") if isinstance(c, dict) else getattr(c, "id", None)
            name = c.get("name") if isinstance(c, dict) else getattr(c, "name", f"Conexión #{cid}")
            self.cbo_sources.addItem(str(name), cid)
            if current_conn_id is not None and cid == current_conn_id:
                selected_idx = i

        if self.cbo_sources.count() > 0:
            self.cbo_sources.setCurrentIndex(selected_idx)
        self.cbo_sources.blockSignals(False)

    def set_dirty(self, is_dirty: bool):
        """Muestra u oculta la etiqueta de cambios pendientes."""
        self.lbl_dirty.setVisible(is_dirty)

    # -------------------------------------------------------------------------
    # Manejadores de Eventos Internos
    # -------------------------------------------------------------------------
    def _on_profile_changed(self):
        pid = self.get_current_profile_id()
        if pid is not None:
            self.profile_selected.emit(str(pid))
        else:
            text = self.get_current_profile_name()
            if text:
                self.profile_selected.emit(text)

    def _on_source_changed(self):
        cid = self.get_current_connection_id()
        if cid is not None:
            self.connection_changed.emit(cid)

    def apply_density(self, metrics: DensityMetrics) -> None:
        self._density = metrics
        self._layout.setContentsMargins(0, 2, 0, 2)
        self._layout.setSpacing(metrics.layout_spacing)
        self.cbo_profiles.setMinimumWidth(170 if metrics.is_compact else 200)
        self.cbo_sources.setMinimumWidth(190 if metrics.is_compact else 220)
        self._apply_theme(self._tokens)

    def _apply_theme(self, tokens: ThemeTokens):
        self._tokens = tokens
        label_style = (
            f"color: {tokens.text_primary}; font-size: {self._density.font_size}px; "
            "font-weight: bold;"
        )
        self.lbl_profile.setStyleSheet(label_style)
        self.lbl_source.setStyleSheet(label_style)

        self.btn_save_profile.setIcon(
            IconProvider.get_icon(AppIcon.ACTION_SAVE, color=tokens.text_primary)
        )
        self.btn_new_profile.setIcon(IconProvider.get_icon(AppIcon.ACTION_ADD, color=tokens.border_focus))
        self.btn_del_profile.setIcon(IconProvider.get_icon(AppIcon.ACTION_DELETE, color=tokens.semantic_error))
        self.lbl_dirty.setStyleSheet(
            f"color: {tokens.semantic_warning}; font-weight: bold; "
            f"font-size: {self._density.font_size_small}px;"
        )