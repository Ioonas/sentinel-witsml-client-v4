"""Hoja de estilo Qt generada a partir de los tokens Industrial Slate."""
from ui.styles.tokens import DARK, FONT_MONO, FONT_UI, Palette


def stylesheet(p: Palette = DARK) -> str:
    return f"""
    QWidget {{ background: {p.bg_canvas}; color: {p.text_primary}; font-family: {FONT_UI}; font-size: 10pt; }}
    QFrame#Surface, QTreeWidget, QTabWidget::pane, QPlainTextEdit, QTableWidget {{
        background: {p.bg_surface}; border: 1px solid {p.border_default}; border-radius: 6px; }}
    QListWidget#Nav {{ background: {p.bg_surface}; border: none; border-right: 1px solid {p.border_default};
        padding: 8px 0; outline: 0; }}
    QListWidget#Nav::item {{ padding: 10px 16px; color: {p.text_secondary}; border-left: 3px solid transparent; }}
    QListWidget#Nav::item:selected {{ background: {p.bg_elevated}; color: {p.text_primary};
        border-left: 3px solid {p.accent_primary}; }}
    QLabel#Title {{ font-size: 14pt; font-weight: 600; }}
    QLabel#Muted {{ color: {p.text_secondary}; }}
    QLabel#Subtitle {{ font-size: 12pt; font-weight: 600; }}
    QGroupBox {{ border: 1px solid {p.border_default}; border-radius: 6px; margin-top: 14px; padding: 10px 8px 8px 8px; }}
    QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; color: {p.text_secondary}; }}
    QLabel#Mono, QPlainTextEdit {{ font-family: {FONT_MONO}; font-size: 9pt; }}
    QLineEdit, QComboBox, QSpinBox {{ background: {p.bg_surface}; border: 1px solid {p.border_default};
        border-radius: 4px; padding: 5px 8px; selection-background-color: {p.accent_primary}; }}
    QLineEdit:focus, QComboBox:focus {{ border: 1px solid {p.focus}; }}
    QPushButton {{ background: {p.bg_elevated}; border: 1px solid {p.border_default}; border-radius: 4px;
        padding: 6px 14px; }}
    QToolButton {{ background: {p.bg_elevated}; border: 1px solid {p.border_default}; border-radius: 4px;
        padding: 6px 14px; }}
    QToolButton#Primary {{ background: {p.accent_primary}; color: {p.on_accent}; border-color: {p.accent_primary};
        padding-right: 22px; }}
    QToolButton#Primary:disabled {{ background: {p.bg_elevated}; color: {p.text_disabled};
        border-color: {p.border_default}; }}
    QToolButton::menu-indicator {{ subcontrol-position: right center; right: 6px; }}
    QCheckBox::indicator, QListWidget::indicator, QTableWidget::indicator, QRadioButton::indicator {{
        width: 14px; height: 14px; border: 1px solid {p.text_secondary}; background: {p.bg_surface}; }}
    QCheckBox::indicator, QListWidget::indicator, QTableWidget::indicator {{ border-radius: 3px; }}
    QRadioButton::indicator {{ border-radius: 8px; }}
    QCheckBox::indicator:checked, QListWidget::indicator:checked, QTableWidget::indicator:checked,
    QRadioButton::indicator:checked {{
        background: {p.accent_primary}; border-color: {p.focus}; }}
    QMenu {{ background: {p.bg_surface}; border: 1px solid {p.border_default}; padding: 4px; }}
    QMenu::item {{ padding: 6px 24px 6px 16px; border-radius: 3px; }}
    QMenu::item:selected {{ background: {p.accent_primary}; color: {p.on_accent}; }}
    QMenu::item:disabled {{ color: {p.text_disabled}; }}
    QMenu::separator {{ height: 1px; background: {p.border_default}; margin: 4px 8px; }}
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
    QTreeWidget::item {{ padding: 3px 2px; }}
    QTreeWidget::item:selected, QTableWidget::item:selected {{ background: {p.accent_primary}; color: {p.on_accent}; }}
    QHeaderView::section {{ background: {p.bg_elevated}; color: {p.text_secondary}; border: none; padding: 4px 6px; }}
    QTabBar::tab {{ background: transparent; color: {p.text_secondary}; padding: 6px 14px;
        border-bottom: 2px solid transparent; }}
    QTabBar::tab:selected {{ color: {p.text_primary}; border-bottom: 2px solid {p.accent_primary}; }}
    QLabel#Badge {{ border-radius: 9px; padding: 2px 10px; font-weight: 600; }}
    QLabel#Badge[state="ok"] {{ background: {p.success}; color: {p.on_accent}; }}
    QLabel#Badge[state="busy"] {{ background: {p.warning}; color: {p.on_accent}; }}
    QLabel#Badge[state="error"] {{ background: {p.danger}; color: {p.on_accent}; }}
    QLabel#Badge[state="idle"] {{ background: {p.bg_elevated}; color: {p.text_secondary}; }}
    QFrame#Message {{ border-radius: 4px; padding: 2px; }}
    QFrame#Message[kind="error"] {{ background: {p.danger}; }}
    QFrame#Message[kind="info"] {{ background: {p.bg_elevated}; }}
    QFrame#Message QLabel {{ background: transparent; color: {p.text_primary}; }}
    QFrame#Message[kind="error"] QLabel {{ color: {p.on_accent}; }}
    QStatusBar {{ background: {p.bg_surface}; border-top: 1px solid {p.border_default}; color: {p.text_secondary}; }}
    """
