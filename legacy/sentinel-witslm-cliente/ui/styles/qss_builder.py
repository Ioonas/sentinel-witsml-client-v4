"""
ui/styles/qss_builder.py
Generador dinámico de hojas de estilo QSS mediante interpolación de tokens de diseño.
Alineado con el sistema de diseño Industrial Slate: estandariza QComboBox desplegable,
tooltips globales, fondos entre paneles (QSplitter, QStackedWidget) y elimina bordes blancos.
"""
from typing import Optional

from ui.styles.density import COMFORTABLE_DENSITY, DensityMetrics
from ui.styles.tokens import ThemeTokens


class QSSBuilder:
    _TEMPLATE = """
    /* =========================================================================
       1. REGLAS BASE GLOBALES, VENTANAS Y LIENZO
       ========================================================================= */
    QWidget {
        background-color: @bg_canvas;
        color: @text_primary;
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
        font-size: @font_size;
    }

    QMainWindow, QStackedWidget {
        background-color: @bg_canvas;
    }

    QLabel {
        background-color: transparent;
        color: @text_primary;
    }

    QDialog {
        background-color: @bg_surface;
        color: @text_primary;
        border: 1px solid @border_default;
        border-radius: 6px;
    }

    /* Tooltips Globales Industriales */
    QToolTip {
        background-color: @bg_elevated;
        color: @text_primary;
        border: 1px solid @border_focus;
        border-radius: 4px;
        padding: @tooltip_padding;
        font-size: @font_size_small;
    }

    /* Divisores entre paneles (QSplitter) */
    QSplitter {
        background-color: @bg_canvas;
    }

    QSplitter::handle {
        background-color: @border_subtle;
    }

    QSplitter::handle:hover {
        background-color: @border_focus;
    }

    /* Menús Contextuales y Menús Desplegables Emergentes */
    QMenu {
        background-color: @bg_surface;
        color: @text_primary;
        border: 1px solid @border_default;
        border-radius: 6px;
        padding: @menu_padding;
    }

    QMenu::item {
        background-color: transparent;
        padding: @menu_item_padding;
        border-radius: 4px;
        color: @text_primary;
    }

    QMenu::item:selected {
        background-color: @accent_primary;
        color: #FFFFFF;
    }

    QMenu::separator {
        height: 1px;
        background-color: @border_subtle;
        margin: @menu_padding @menu_item_padding_h;
    }

    /* =========================================================================
       2. CONTROLES DE ENTRADA, FORMULARIOS Y QCOMBOBOX INTEGRAL
       ========================================================================= */
    QLineEdit, QDoubleSpinBox, QSpinBox {
        background-color: @bg_canvas;
        color: @text_primary;
        border: 1px solid @border_default;
        border-radius: 4px;
        padding: @input_padding;
        font-size: @font_size;
    }

    QLineEdit:focus, QDoubleSpinBox:focus, QSpinBox:focus {
        border: 1px solid @border_focus;
        background-color: @bg_surface;
    }

    QLineEdit:disabled, QComboBox:disabled {
        color: @text_disabled;
        background-color: @bg_canvas;
        border-color: @border_subtle;
    }

    /* Selector QComboBox cerrado */
    QComboBox {
        background-color: @bg_canvas;
        color: @text_primary;
        border: 1px solid @border_default;
        border-radius: 4px;
        padding: @combo_padding;
        font-size: @font_size;
        min-height: @combo_min_height;
    }

    QComboBox:hover {
        border-color: @border_focus;
    }

    QComboBox:focus, QComboBox:on {
        border: 1px solid @border_focus;
        background-color: @bg_surface;
    }

    QComboBox::drop-down {
        subcontrol-origin: padding;
        subcontrol-position: top right;
        width: @combo_dropdown_width;
        border-left: 1px solid @border_default;
        border-top-right-radius: 4px;
        border-bottom-right-radius: 4px;
        background-color: @bg_surface;
    }

    QComboBox::drop-down:hover {
        background-color: @bg_elevated;
    }

    QComboBox::down-arrow {
        width: 0;
        height: 0;
        border-left: 4px solid transparent;
        border-right: 4px solid transparent;
        border-top: 5px solid @text_secondary;
        margin: auto;
    }

    QComboBox::down-arrow:on, QComboBox::down-arrow:hover {
        border-top: 5px solid @text_primary;
    }

    /* Vista emergente (Popup / Menú desplegable) de QComboBox */
    QComboBox QAbstractItemView {
        background-color: @bg_surface;
        color: @text_primary;
        border: 1px solid @border_default;
        border-radius: 4px;
        selection-background-color: @accent_primary;
        selection-color: #FFFFFF;
        outline: none;
        padding: @menu_padding;
    }

    QComboBox QAbstractItemView::item {
        min-height: @combo_item_min_height;
        padding: @input_padding;
        border-radius: 3px;
        color: @text_primary;
        background-color: transparent;
    }

    QComboBox QAbstractItemView::item:hover {
        background-color: @bg_elevated;
        color: @text_primary;
    }

    QComboBox QAbstractItemView::item:selected {
        background-color: @accent_primary;
        color: #FFFFFF;
    }

    /* =========================================================================
       3. BOTONERAS Y ACCIONES
       ========================================================================= */
    QPushButton {
        background-color: @bg_elevated;
        color: @text_primary;
        border: 1px solid @border_default;
        border-radius: 4px;
        padding: @button_padding;
        font-weight: 600;
    }

    QPushButton:hover {
        background-color: @accent_primary;
        border-color: @border_focus;
        color: #FFFFFF;
    }

    QPushButton:pressed {
        background-color: @bg_canvas;
    }

    QPushButton[variant="primary"] {
        background-color: @accent_primary;
        border-color: @accent_primary;
        color: @text_on_accent;
    }

    QPushButton[variant="primary"]:hover {
        background-color: @accent_hover;
        border-color: @border_focus;
        color: @text_on_accent;
    }

    QPushButton[variant="primary"]:pressed {
        background-color: @accent_primary;
    }

    QPushButton[variant="primary"]:disabled {
        background-color: @bg_surface;
        border-color: @border_subtle;
        color: @text_disabled;
    }

    QPushButton:disabled {
        color: @text_disabled;
        border-color: @border_subtle;
        background-color: @bg_surface;
    }

    /* =========================================================================
       4. TABLAS Y CABECERAS
       ========================================================================= */
    QTableWidget {
        background-color: @bg_surface;
        alternate-background-color: @bg_canvas;
        color: @text_primary;
        gridline-color: @border_subtle;
        border: 1px solid @border_default;
        border-radius: 6px;
        selection-background-color: @selection_bg;
        selection-color: @selection_fg;
    }

    QTableWidget::item, QTableView::item {
        padding: @table_item_padding;
    }

    QTextEdit, QPlainTextEdit {
        background-color: @bg_canvas;
        color: @text_primary;
        border: 1px solid @border_default;
        border-radius: 4px;
        padding: @input_padding;
        font-size: @font_size;
    }

    QHeaderView::section {
        background-color: @bg_elevated;
        color: @text_secondary;
        border: 1px solid @border_subtle;
        padding: @header_padding;
        font-weight: bold;
        font-size: @font_size_small;
    }

    /* =========================================================================
       5. PESTAÑAS (QTABWIDGET)
       ========================================================================= */
    QTabWidget::pane {
        border: 1px solid @border_default;
        background-color: @bg_canvas;
        border-radius: 4px;
    }

    QTabBar::tab {
        background-color: @bg_surface;
        color: @text_secondary;
        padding: @tab_padding;
        border-top-left-radius: 4px;
        border-top-right-radius: 4px;
        margin-right: 2px;
        font-weight: 600;
    }

    QTabBar::tab:selected {
        background-color: @bg_canvas;
        color: @text_primary;
        border-top: 2px solid @accent_primary;
    }

    /* =========================================================================
       6. SCROLLBARS INDUSTRIALES
       ========================================================================= */
    QScrollBar:vertical {
        background-color: @bg_canvas;
        width: @scrollbar_size;
        margin: 0px;
    }

    QScrollBar::handle:vertical {
        background-color: @border_default;
        border-radius: 4px;
        min-height: @scrollbar_min_handle;
    }

    QScrollBar::handle:vertical:hover {
        background-color: @border_focus;
    }

    QScrollBar:horizontal {
        background-color: @bg_canvas;
        height: @scrollbar_size;
        margin: 0px;
    }

    QScrollBar::handle:horizontal {
        background-color: @border_default;
        border-radius: 4px;
        min-width: @scrollbar_min_handle;
    }

    QScrollBar::handle:horizontal:hover {
        background-color: @border_focus;
    }
    """

    @classmethod
    def build_stylesheet(
        cls,
        tokens: ThemeTokens,
        density: Optional[DensityMetrics] = None,
    ) -> str:
        qss = cls._TEMPLATE
        metrics = density or COMFORTABLE_DENSITY

        # Se reemplazan primero los placeholders más largos para evitar que
        # @font_size consuma accidentalmente @font_size_small.
        density_values = {
            "font_size": f"{metrics.font_size}px",
            "font_size_small": f"{metrics.font_size_small}px",
            "font_size_title": f"{metrics.font_size_title}px",
            "control_height": f"{metrics.control_height}px",
            "button_padding": f"{metrics.button_padding_v}px {metrics.button_padding_h}px",
            "input_padding": f"{metrics.input_padding_v}px {metrics.input_padding_h}px",
            "combo_padding": (
                f"{metrics.input_padding_v}px {metrics.combo_dropdown_width}px "
                f"{metrics.input_padding_v}px {metrics.input_padding_h}px"
            ),
            "combo_min_height": f"{metrics.combo_min_height}px",
            "combo_dropdown_width": f"{metrics.combo_dropdown_width}px",
            "combo_item_min_height": f"{metrics.combo_item_min_height}px",
            "table_item_padding": f"{metrics.table_item_padding}px",
            "header_padding": f"{metrics.header_padding_v}px {metrics.header_padding_h}px",
            "tab_padding": f"{metrics.tab_padding_v}px {metrics.tab_padding_h}px",
            "menu_padding": f"{metrics.menu_padding}px",
            "menu_item_padding": (
                f"{metrics.menu_item_padding_v}px 24px "
                f"{metrics.menu_item_padding_v}px {metrics.menu_item_padding_h}px"
            ),
            "menu_item_padding_h": f"{metrics.menu_item_padding_h}px",
            "tooltip_padding": f"{metrics.tooltip_padding_v}px {metrics.tooltip_padding_h}px",
            "scrollbar_size": f"{metrics.scrollbar_size}px",
            "scrollbar_min_handle": f"{metrics.scrollbar_min_handle}px",
        }
        for key in sorted(density_values, key=len, reverse=True):
            qss = qss.replace(f"@{key}", density_values[key])

        for key in sorted(dir(tokens), key=len, reverse=True):
            if not key.startswith("_") and isinstance(getattr(tokens, key), str):
                qss = qss.replace(f"@{key}", getattr(tokens, key))
        return qss