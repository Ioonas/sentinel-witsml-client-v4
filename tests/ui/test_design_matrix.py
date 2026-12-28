"""Matriz de pruebas de diseño: resolución, letra grande, tema y estados sin texto cortado ni cifras que bailan.

Cubre el panel de Transmisión (la vista más densa). DPI 125/150 % y la ventana maximizada en Windows
real se verifican a mano: aquí Qt corre sin escalado de pantalla.
"""
import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QFont  # noqa: E402
from features.channel_mapping.domain.mapping import ChannelMapping, MappingProfile  # noqa: E402
from features.transmission.presentation.transmission_panel import DEST_COLUMNS, TransmissionPanel  # noqa: E402
from features.wits0_ingestion.domain.destinations import Destination  # noqa: E402
from features.wits0_ingestion.domain.sources import SourceConfig, TransportKind  # noqa: E402
from tests.ui.test_destinations_ui import PRINCIPAL, world  # noqa: E402,F401
from tests.ui.test_wits0_panels import app  # noqa: E402,F401
from ui.styles.theme import stylesheet  # noqa: E402
from ui.styles.tokens import DARK, LIGHT  # noqa: E402

SIZES = [(1280, 720), (1920, 1080)]
FONT_PT = [10.0, 14.0]
THEMES = {"dark": DARK, "light": LIGHT}
LONG = Destination("Respaldo de la cuenta de producción", well="Pozo Tamaulipas 12",
                   wellbore="Agujero principal", log="Tiempo real 00", log_name="RT 00")


@pytest.fixture
def look(app):
    """Aplica tema y letra del sistema, y los restaura al terminar la prueba."""
    original_font, original_sheet = app.font(), app.styleSheet()

    def apply(theme: str, pt: float):
        font = QFont(original_font)
        font.setPointSizeF(pt)
        app.setFont(font)
        app.setStyleSheet(stylesheet(THEMES[theme], base_pt=pt))

    yield apply
    app.setFont(original_font)
    app.setStyleSheet(original_sheet)


def panel(w, width, height):
    profile = MappingProfile("Depth_RN", "depth", "0110", "DMEA", "m", [
        ChannelMapping("0113", "RPM", "rpm"), ChannelMapping("0121", "WOB", "kN")])
    w["ctrl"].put_profile(profile)
    w["ctrl"].save_profile_by_name("Depth_RN")
    w["ctrl"].save_source(SourceConfig("Equipo", TransportKind.UDP, profile_name="Depth_RN",
                                       destinations=[PRINCIPAL, LONG]))
    p = TransmissionPanel(w["ctrl"])
    p.resize(width, height)
    p.show()
    p.select("Equipo")
    p.tabs.setCurrentIndex(1)  # pestaña Destinos
    return p


@pytest.mark.parametrize("size", SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
@pytest.mark.parametrize("pt", FONT_PT, ids=lambda v: f"{v:g}pt")
@pytest.mark.parametrize("theme", list(THEMES))
def test_destination_headers_and_long_location_are_not_clipped(world, look, app, size, pt, theme):
    look(theme, pt)
    p = panel(world, *size)
    app.processEvents()
    t = p.dest_table
    header = t.horizontalHeader()
    for c in range(t.columnCount()):
        text = t.horizontalHeaderItem(c).text()
        assert header.fontMetrics().horizontalAdvance(text) <= header.sectionSize(c), text
    last = len(DEST_COLUMNS) - 1
    row = t.rowCount() - 1  # el destino largo
    assert t.item(row, last).text() == "Pozo Tamaulipas 12 › Agujero principal › RT 00"
    assert t.fontMetrics().horizontalAdvance(t.item(row, last).text()) <= header.sectionSize(last)


@pytest.mark.parametrize("theme", list(THEMES))
def test_live_numbers_are_right_aligned_and_fixed_width(world, look, app, theme):
    look(theme, 10.0)
    p = panel(world, 1280, 720)
    numeric = [DEST_COLUMNS.index(name) for name in ("Enviadas", "Al repaso", "Sin enviar", "Canales")]
    for c in numeric:
        item = p.dest_table.item(0, c)
        assert item.textAlignment() & Qt.AlignmentFlag.AlignRight, DEST_COLUMNS[c]
        assert item.font().styleHint() == QFont.StyleHint.Monospace, DEST_COLUMNS[c]
    value = p.channel_table.item(0, 5)  # Último valor de la curva índice
    assert value.textAlignment() & Qt.AlignmentFlag.AlignRight


def test_sent_counts_are_separate_columns_not_one_text(world, look, app):
    look("dark", 10.0)
    p = panel(world, 1280, 720)  # sin datos vivos: cada cifra va sola en su columna
    for c in ("Enviadas", "Al repaso", "Sin enviar"):
        assert " · " not in p.dest_table.item(0, DEST_COLUMNS.index(c)).text()


@pytest.mark.parametrize("size", SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
def test_maximized_window_keeps_the_table_visible(world, look, app, size):
    look("dark", 10.0)
    p = panel(world, *size)
    p.showMaximized()
    app.processEvents()
    assert p.dest_table.isVisible() and p.dest_table.width() > 0


def test_empty_and_disconnected_states_render_without_errors(world, look, app):
    look("light", 14.0)
    p = TransmissionPanel(world["ctrl"])  # sin fuentes
    p.resize(1280, 720)
    p.show()
    app.processEvents()
    assert p.grab().width() > 0
    panel(world, 1280, 720)  # fuente creada, sin conexión al servidor
    app.processEvents()
