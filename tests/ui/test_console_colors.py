"""La consola muestra datos y mensajes del sistema con colores distintos."""
import pytest

pytest.importorskip("PySide6")
from PySide6.QtGui import QTextCursor  # noqa: E402

from features.wits0_ingestion.domain.sources import SourceConfig, TransportKind  # noqa: E402
from features.wits0_ingestion.presentation.console_format import COLORS  # noqa: E402
from features.wits0_ingestion.presentation.sources_panel import SourcesPanel  # noqa: E402
from tests.ui.test_destinations_ui import world  # noqa: E402,F401  # noqa: E402,F401
from tests.ui.test_wits0_panels import app  # noqa: E402,F401  # noqa: E402,F401


def color_of(console, text):
    doc = console.document()
    pos = doc.toPlainText().index(text)
    cur = QTextCursor(doc)
    cur.setPosition(pos)
    cur.setPosition(pos + len(text), QTextCursor.MoveMode.KeepAnchor)
    return cur.charFormat().foreground().color().name().lower()


@pytest.fixture
def panel(world):
    world["ctrl"].save_source(SourceConfig("Mon", TransportKind.UDP))
    p = SourcesPanel(world["ctrl"])
    p.sources.setCurrentRow(0)
    return p


def test_channel_and_value_are_colored_apart(world, panel):
    world["ctrl"].raw.emit("Mon", "01081250.00\r\n")
    assert color_of(panel.console, "0108") == COLORS["dark"]["channel"].lower()
    assert color_of(panel.console, "1250.00") == COLORS["dark"]["data"].lower()


def test_delimiters_use_their_own_color(world, panel):
    world["ctrl"].raw.emit("Mon", "&&\r\n")
    assert color_of(panel.console, "&&") == COLORS["dark"]["delimiter"].lower()


def test_status_change_writes_a_colored_system_line(world, panel):
    world["ctrl"].status.emit("Mon", "connected", "10.0.0.5:5000")
    assert "conectado: 10.0.0.5:5000" in panel.console.toPlainText()
    assert color_of(panel.console, "conectado: 10.0.0.5:5000") == COLORS["dark"]["ok"].lower()


def test_error_line_has_marker_and_error_color(world, panel):
    world["ctrl"].status.emit("Mon", "error", "puerto ocupado")
    assert "▌ error: puerto ocupado" in panel.console.toPlainText()
    assert color_of(panel.console, "▌ error: puerto ocupado") == COLORS["dark"]["error"].lower()
