"""
features/channel_mapping/presentation/views/mapping_action_bar_widget.py
Barra de acciones inferiores y persistencia con estética Industrial Slate.
"""
from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QPushButton, QMenu, QLabel
)
from PySide6.QtCore import QSize, Signal, Qt
from PySide6.QtGui import QAction

from ui.styles.density import DensityManager, DensityMetrics
from ui.styles.icons import AppIcon
from ui.styles.icon_provider import IconProvider
from ui.styles.theme_manager import ThemeManager
from ui.styles.tokens import ThemeTokens


class MappingActionBarWidget(QWidget):
    wizard_requested = Signal()
    add_channel_requested = Signal()
    delete_selected_requested = Signal()
    apply_profile_requested = Signal()
    import_requested = Signal()
    export_requested = Signal()
    save_requested = Signal()

    def __init__(self, parent=None):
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
        self._layout.setSpacing(8)

        self.btn_wizard = QPushButton(" Asistente de Mapeo...")
        self.btn_wizard.clicked.connect(self.wizard_requested.emit)
        self._layout.addWidget(self.btn_wizard)

        self.btn_add = QPushButton(" Agregar Canal")
        self.btn_add.clicked.connect(self.add_channel_requested.emit)
        self._layout.addWidget(self.btn_add)

        self.btn_del = QPushButton(" Eliminar")
        self.btn_del.clicked.connect(self.delete_selected_requested.emit)
        self._layout.addWidget(self.btn_del)

        self.btn_tools = QPushButton(" Herramientas y Archivos ▾")
        self.tools_menu = QMenu(self)

        self.act_profile = QAction("Aplicar Plantilla Operativa...", self)
        self.act_profile.triggered.connect(self.apply_profile_requested.emit)

        self.act_import = QAction("Importar (JSON / CSV)...", self)
        self.act_import.triggered.connect(self.import_requested.emit)

        self.act_export = QAction("Exportar Pestaña Activa...", self)
        self.act_export.triggered.connect(self.export_requested.emit)

        self.tools_menu.addAction(self.act_profile)
        self.tools_menu.addAction(self.act_import)
        self.tools_menu.addAction(self.act_export)
        self.btn_tools.setMenu(self.tools_menu)
        self._layout.addWidget(self.btn_tools)

        self._layout.addStretch()

        self.lbl_dirty = QLabel(" Cambios pendientes de guardar")
        self.lbl_dirty.setVisible(False)
        self._layout.addWidget(self.lbl_dirty)

        self.btn_save = QPushButton(" Guardar Cambios")
        self.btn_save.setProperty("variant", "primary")
        self.btn_save.clicked.connect(self.save_requested.emit)
        self._layout.addWidget(self.btn_save)

    def set_dirty(self, is_dirty: bool):
        self.lbl_dirty.setVisible(is_dirty)

    def apply_density(self, metrics: DensityMetrics) -> None:
        self._density = metrics
        self._layout.setContentsMargins(0, 2, 0, 2)
        self._layout.setSpacing(metrics.layout_spacing)
        self._apply_theme(self._tokens)

    def _apply_theme(self, tokens: ThemeTokens):
        self._tokens = tokens
        for button in (
            self.btn_wizard,
            self.btn_add,
            self.btn_del,
            self.btn_tools,
            self.btn_save,
        ):
            button.setIconSize(QSize(self._density.icon_size, self._density.icon_size))

        self.btn_wizard.setIcon(
            IconProvider.get_icon(AppIcon.ACTION_WIZARD, color=tokens.text_primary)
        )
        self.btn_add.setIcon(IconProvider.get_icon(AppIcon.ACTION_ADD, color=tokens.border_focus))
        self.btn_del.setIcon(IconProvider.get_icon(AppIcon.ACTION_DELETE, color=tokens.semantic_error))
        self.btn_tools.setIcon(IconProvider.get_icon(AppIcon.TOOLS_MENU, color=tokens.text_secondary))
        self.btn_save.setIcon(
            IconProvider.get_icon(AppIcon.ACTION_SAVE, color=tokens.text_on_accent)
        )

        self.act_profile.setIcon(IconProvider.get_icon(AppIcon.ACTION_DUPLICATE, color=tokens.text_secondary))
        self.act_import.setIcon(IconProvider.get_icon(AppIcon.ACTION_IMPORT, color=tokens.text_secondary))
        self.act_export.setIcon(IconProvider.get_icon(AppIcon.ACTION_EXPORT, color=tokens.text_secondary))

        self.lbl_dirty.setStyleSheet(f"""
            color: {tokens.semantic_warning};
            font-weight: bold;
            font-size: {self._density.font_size_small}px;
        """)