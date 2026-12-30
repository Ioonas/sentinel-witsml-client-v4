"""Auditoría visual (2026-12-29): una prueba por hallazgo del relevamiento. Ver docs/superpowers/specs/2026-12-29-auditoria-visual-design.md."""
import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtGui import QFontMetrics  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QFormLayout, QLineEdit, QListWidget, QPushButton, QScrollArea, QTableWidget,
    QToolButton,
)
from features.channel_mapping.domain.mapping import ChannelMapping, MappingProfile  # noqa: E402
from features.channel_mapping.presentation.mapping_panel import COL_OFFSET, MappingPanel  # noqa: E402
from features.witsml_transmission.presentation.witsml_controller import WitsmlController  # noqa: E402
from features.witsml_transmission.presentation.witsml_panel import WitsmlPanel  # noqa: E402
from tests.unit.fakes import FakeWmls  # noqa: E402
from tests.ui.test_wits0_panels import app, env  # noqa: E402,F401
from ui.fit import refit_placeholder  # noqa: E402
from ui.flow_guide import FlowGuide  # noqa: E402
from ui.styles.lists import style_source_list  # noqa: E402
from ui.styles.theme import stylesheet  # noqa: E402
from ui.styles.tokens import DARK  # noqa: E402
from ui.tables import align_headers  # noqa: E402


# 1 · combos sin borde residual; campo de dogleg con el mismo estilo que los demás campos
def test_combo_drop_down_is_styled_by_the_theme():
    s = stylesheet(DARK, base_pt=10)
    assert "QComboBox::drop-down" in s
    assert "QDoubleSpinBox" in s


# 2 · separación entre fuentes en la lista
def test_source_list_leaves_space_between_items(app):
    lst = QListWidget()
    style_source_list(lst)
    lst.addItem("Equipo principal\nTCP → RT")
    lst.addItem("Puerto serie\nSerie → RT")
    lst.resize(240, 200)
    lst.show()
    app.processEvents()
    first, second = lst.visualItemRect(lst.item(0)), lst.visualItemRect(lst.item(1))
    assert second.top() - first.bottom() >= 4


def test_source_panels_use_the_separated_list(app, env):
    from features.wits0_ingestion.presentation.sources_panel import SourcesPanel
    from features.transmission.presentation.transmission_panel import TransmissionPanel
    _, _, _, ctrl, _, _ = env
    assert SourcesPanel(ctrl).sources.spacing() >= 4
    assert TransmissionPanel(ctrl).sources.spacing() >= 4


# 7 · encabezados alineados como sus celdas
def test_align_headers_right_for_numeric_columns(app):
    t = QTableWidget(1, 3)
    t.setHorizontalHeaderLabels(["Código", "Offset", "Descripción"])
    align_headers(t, right={1})
    assert t.horizontalHeaderItem(1).textAlignment() & Qt.AlignmentFlag.AlignRight
    assert t.horizontalHeaderItem(2).textAlignment() & Qt.AlignmentFlag.AlignLeft


def test_mapping_offset_header_is_right_aligned(app, env):
    _, _, _, ctrl, _, _ = env
    ctrl.put_profile(MappingProfile("F", "depth", "0110", "DMEA", "m", [ChannelMapping("0142", "TQA", "N.m")]))
    p = MappingPanel(ctrl)
    p.show_profile("F")
    assert p.channels.horizontalHeaderItem(COL_OFFSET).textAlignment() & Qt.AlignmentFlag.AlignRight


# 3 · textos de campos del Servidor WMLS caben en el campo
def test_server_placeholders_fit_their_fields(app):
    app.setStyleSheet(stylesheet(DARK, base_pt=10))  # con el tema, como en la app
    try:
        port = FakeWmls()
        panel = WitsmlPanel(WitsmlController(lambda u, n, p: port))
        panel.resize(1046, 720)  # ancho real del contenido: 1280 menos la barra lateral
        panel.show()
        for _ in range(4):
            app.processEvents()
        for field in (panel.user, panel.password):
            # 16 px de relleno y borde, 12 px de margen y 24 px por cada ícono del borde (el ojo)
            needed = (QFontMetrics(field.font()).horizontalAdvance(field.placeholderText()) + 16 + 12
                      + 24 * len(field.actions()))
            assert field.width() >= needed, field.placeholderText()
        # el texto de ayuda guardado es más largo: el campo se vuelve a medir
        panel.password.setPlaceholderText("Guardada (o escribe otra)")
        refit_placeholder(panel.password)
        app.processEvents()
        needed = QFontMetrics(panel.password.font()).horizontalAdvance(panel.password.placeholderText()) + 28 + 12 + 24
        assert panel.password.minimumWidth() >= needed
    finally:
        app.setStyleSheet("")


# 5 · etiquetas separadas de sus campos en los formularios de diálogo
def test_form_labels_have_room_before_their_fields(app):
    from features.wits0_ingestion.presentation.destination_dialog import DestinationDialog
    dlg = DestinationDialog(None, MappingProfile("P", "depth", "0110", "DMEA", "m", []))
    forms = dlg.findChildren(QFormLayout)
    assert forms
    assert all(f.horizontalSpacing() >= 8 for f in forms)


# 6 · guía: cada columna con su propia área de desplazamiento
def test_flow_guide_columns_scroll_independently(app):
    guide = FlowGuide(None, first_time=True)
    areas = guide.findChildren(QScrollArea)
    assert len(areas) >= 2
    assert all(a.widgetResizable() for a in areas)


# 5 · botones solo de ícono tienen ayuda visible
def test_icon_only_buttons_have_tooltips(app):
    port = FakeWmls()
    panel = WitsmlPanel(WitsmlController(lambda u, n, p: port))
    # los botones de borrar de los campos de texto los crea Qt: no son del operador
    buttons = panel.findChildren(QToolButton) + panel.findChildren(QPushButton)
    icon_only = [b for b in buttons
                 if not b.text() and not b.icon().isNull() and not isinstance(b.parent(), QLineEdit)]
    assert icon_only
    assert all(b.toolTip() for b in icon_only)


# 4 · estados vacíos del Servidor a la misma altura
def test_server_empty_states_share_their_top(app):
    port = FakeWmls()
    panel = WitsmlPanel(WitsmlController(lambda u, n, p: port))
    panel.resize(1046, 720)  # ancho real del contenido: 1280 menos la barra lateral
    panel.show()
    for _ in range(4):
        app.processEvents()
    # el ícono es lo que se ve: debe quedar a la misma altura en ambos estados
    a = panel.contents_empty.glyph.mapTo(panel, QPoint(0, 0)).y()
    b = panel.detail_empty.glyph.mapTo(panel, QPoint(0, 0)).y()
    assert abs(a - b) <= 2


def test_duplicate_and_export_say_what_they_do(app, env):
    """Hallazgo 5: «Duplicar» y «Exportar» tienen texto además de su ícono."""
    _, _, _, ctrl, _, _ = env
    p = MappingPanel(ctrl)
    assert p.duplicate_btn.text() == "Duplicar"
    assert p.export_btn.text().startswith("Exportar")


def test_checked_checkbox_shows_a_check_mark_not_only_a_fill():
    import re
    s = stylesheet(DARK, base_pt=10)
    assert re.search(r"QCheckBox::indicator:checked\s*\{[^}]*image: url\(", s)


def test_checked_radio_shows_a_dot_not_only_a_fill():
    import re
    s = stylesheet(DARK, base_pt=10)
    assert re.search(r"QRadioButton::indicator:checked\s*\{[^}]*image: url\(", s)
