"""Hoja de estilo Qt generada a partir de los tokens Industrial Slate."""
from ui.styles.tokens import DARK, FONT_MONO, FONT_UI, Palette
from ui.styles.arrows import arrow_chevron, check_mark, dot_mark


def stylesheet(p: Palette = DARK, base_pt: float = 10.0) -> str:
    """base_pt: tamaño de letra del sistema; respeta "Aumentar el tamaño del texto" de Windows."""
    b = max(10.0, base_pt)

    def pt(factor: float) -> str:
        return f"{round(b * factor, 1):g}pt"

    return f"""
    QWidget {{ background: {p.bg_canvas}; color: {p.text_primary}; font-family: {FONT_UI}; font-size: {pt(1)}; }}
    QFrame#Surface, QTreeWidget, QTabWidget::pane, QPlainTextEdit, QTableWidget {{
        background: {p.bg_surface}; border: 1px solid {p.border_default}; border-radius: 6px; }}
    QListWidget#Nav {{ background: {p.bg_surface}; border: none; border-right: 1px solid {p.border_default};
        padding: 8px 0; outline: 0; }}
    QListWidget#Nav::item {{ padding: 10px 16px; color: {p.text_secondary}; border-left: 3px solid transparent; }}
    QListWidget#Nav::item:selected {{ background: {p.bg_elevated}; color: {p.text_primary};
        border-left: 3px solid {p.accent_primary}; }}
    QLabel#Title {{ font-size: {pt(1.4)}; font-weight: 600; }}
    QLabel#Muted {{ color: {p.text_secondary}; }}
    QLabel#EmptyState {{ color: {p.text_secondary}; font-size: {pt(1.1)}; padding: 24px;
        border: 1px dashed {p.border_default}; border-radius: 6px; }}
    QLabel#SectionTitle {{ color: {p.text_secondary}; font-weight: 600; text-transform: uppercase;
        letter-spacing: 1px; font-size: {pt(0.9)}; padding: 4px 0; }}
    QLabel#Dirty {{ color: {p.warning_text}; }}
    QLabel#Subtitle {{ font-size: {pt(1.2)}; font-weight: 600; }}
    QGroupBox {{ border: 1px solid {p.border_default}; border-radius: 6px; margin-top: 14px; padding: 10px 8px 8px 8px; }}
    QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; color: {p.text_secondary}; }}
    QLabel#Mono, QPlainTextEdit {{ font-family: {FONT_MONO}; font-size: {pt(0.9)}; }}
    QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{ background: {p.bg_surface}; border: 1px solid {p.border_default};
        border-radius: 4px; padding: 5px 8px; selection-background-color: {p.accent_primary}; }}
    QLineEdit:focus, QComboBox:focus {{ border: 1px solid {p.focus}; }}
    QComboBox::drop-down {{ border: none; background: transparent; width: 22px; }}  /* sin el marco del estilo Fusion */
    QComboBox::down-arrow {{ image: url({arrow_chevron(p.text_secondary)}); width: 12px; height: 12px; }}  /* la flecha del tema, no la de Fusion */
    QPushButton {{ background: {p.bg_elevated}; border: 1px solid {p.border_default}; border-radius: 4px;
        padding: 6px 14px; }}
    QToolButton {{ background: {p.bg_elevated}; border: 1px solid {p.border_default}; border-radius: 4px;
        padding: 6px 14px; }}
    QToolButton#Primary {{ background: {p.accent_primary}; color: {p.on_accent}; border-color: {p.accent_primary};
        padding-right: 22px; }}
    QToolButton#Primary:disabled {{ background: {p.bg_elevated}; color: {p.text_disabled};
        border-color: {p.border_default}; }}
    QToolButton[iconOnly="true"] {{ padding: 5px; }}
    QToolButton[iconOnly="true"]:checked {{ background: {p.bg_surface}; border-color: {p.focus}; }}
    QToolButton:hover {{ border-color: {p.focus}; }}
    QToolButton[crumb="true"] {{ background: transparent; border: none; padding: 4px 4px; color: {p.text_secondary}; }}
    QToolButton[crumb="true"]:hover {{ color: {p.text_primary}; text-decoration: underline; }}
    QToolButton[crumb="true"]:disabled {{ color: {p.text_primary}; font-weight: 600; }}
    QToolButton::menu-indicator {{ subcontrol-position: right center; right: 6px; }}
    QCheckBox::indicator, QListWidget::indicator, QTableWidget::indicator, QRadioButton::indicator {{
        width: 14px; height: 14px; border: 1px solid {p.text_secondary}; background: {p.bg_surface}; }}
    QCheckBox::indicator, QListWidget::indicator, QTableWidget::indicator {{ border-radius: 3px; }}
    QRadioButton::indicator {{ border-radius: 8px; }}
    QCheckBox::indicator:checked, QListWidget::indicator:checked, QTableWidget::indicator:checked,
    QRadioButton::indicator:checked {{
        background: {p.accent_primary}; border-color: {p.focus}; }}
    QCheckBox::indicator:checked {{ image: url({check_mark(p.on_accent)}); }}  /* marcado: la marca, además del relleno */
    QRadioButton::indicator:checked {{ image: url({dot_mark(p.on_accent)}); }}  /* marcado: el punto, además del relleno */
    QCheckBox:disabled, QRadioButton:disabled {{ color: {p.text_disabled}; }}
    QCheckBox::indicator:disabled, QRadioButton::indicator:disabled {{ border-color: {p.border_default};
                                                                       background: {p.bg_canvas}; }}
    QMenu {{ background: {p.bg_surface}; border: 1px solid {p.border_default}; padding: 4px; }}
    QMenu::item {{ padding: 6px 24px 6px 16px; border-radius: 3px; }}
    QMenu::item:selected {{ background: {p.accent_primary}; color: {p.on_accent}; }}
    QMenu::item:disabled {{ color: {p.text_disabled}; }}
    QMenu::separator {{ height: 1px; background: {p.border_default}; margin: 4px 8px; }}
    QListWidget#Palette {{ background: {p.bg_surface}; border: 1px solid {p.border_default}; border-radius: 6px; }}
    QListWidget#SourceList::item {{ padding: 5px 6px; }}
    QListWidget#Palette::item {{ padding: 8px 10px; }}
    QListWidget#Palette::item:selected {{ background: {p.accent_primary}; color: {p.on_accent}; }}
    QPushButton:hover {{ border-color: {p.focus}; }}
    QPushButton:focus {{ border: 1px solid {p.focus}; }}
    QPushButton:disabled {{ color: {p.text_disabled}; }}
    QPushButton#Primary {{ background: {p.accent_primary}; color: {p.on_accent}; border-color: {p.accent_primary}; }}
    QPushButton#Primary:disabled {{ background: {p.bg_elevated}; color: {p.text_disabled};
        border-color: {p.border_default}; }}
    QPushButton#Danger {{ color: {p.danger_text}; }}
    QPushButton#Danger:disabled {{ color: {p.text_disabled}; }}
    QLabel#Error {{ color: {p.danger_text}; }}
    QLabel#Warning {{ color: {p.warning_text}; }}
    QLabel#Success {{ color: {p.success_text}; }}
    QTreeWidget::item {{ padding: 3px 2px; }}
    QTreeWidget::item:selected, QTableWidget::item:selected {{ background: {p.accent_primary}; color: {p.on_accent}; }}
    QHeaderView::section {{ background: {p.bg_elevated}; color: {p.text_secondary}; border: none; padding: 4px 6px; }}
    QTabBar::tab {{ background: transparent; color: {p.text_secondary}; padding: 6px 14px;
        border-bottom: 2px solid transparent; }}
    QTabBar::tab:selected {{ color: {p.text_primary}; border-bottom: 2px solid {p.accent_primary}; }}
    QLabel#StepChip {{ border: 1px solid {p.border_default}; border-radius: 10px; padding: 3px 12px;
                      color: {p.text_secondary}; }}
    QLabel#StepChip[state="current"] {{ background: {p.accent_primary}; border-color: {p.accent_primary};
                                       color: {p.on_accent}; font-weight: 600; }}
    QLabel#StepChip[state="done"] {{ color: {p.success_text}; border-color: {p.success}; }}
    QLabel#Badge {{ border-radius: 9px; padding: 2px 10px; font-weight: 600; }}
    QLabel#Badge[state="ok"] {{ background: {p.success}; color: {p.on_accent}; }}
    QLabel#Badge[state="busy"] {{ background: {p.warning}; color: {p.on_accent}; }}
    QLabel#Badge[state="warn"] {{ background: {p.warning}; color: {p.on_accent}; }}
    QLabel#Badge[state="error"] {{ background: {p.danger}; color: {p.on_accent}; }}
    QLabel#Badge[state="idle"] {{ background: transparent; color: {p.text_secondary}; }}
    QFrame#Message {{ border-radius: 4px; padding: 2px; }}
    QFrame#Message[kind="error"] {{ background: {p.danger}; }}
    QFrame#Message[kind="info"] {{ background: {p.bg_elevated}; }}
    QFrame#Message[kind="lock"] {{ background: {p.bg_elevated}; border-left: 3px solid {p.warning}; border-radius: 2px; }}
    QFrame#Message QLabel {{ background: transparent; color: {p.text_primary}; }}
    QFrame#Surface QLabel {{ background: transparent; }}
    QFrame#Message[kind="error"] QLabel {{ color: {p.on_accent}; }}
    QStatusBar {{ background: {p.bg_surface}; border-top: 1px solid {p.border_default}; color: {p.text_secondary}; }}
    """
