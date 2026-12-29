"""Auto-scroll de la consola: con el interruptor activo sigue los datos nuevos; inactivo, no mueve la vista."""
import pytest

pytest.importorskip("PySide6")
from features.wits0_ingestion.domain.sources import SourceConfig, TransportKind  # noqa: E402
from features.wits0_ingestion.presentation.sources_panel import SourcesPanel  # noqa: E402
from tests.ui.test_destinations_ui import world  # noqa: E402,F401  # noqa: E402,F401
from tests.ui.test_wits0_panels import app  # noqa: E402,F401  # noqa: E402,F401
from ui import layout_memory  # noqa: E402


@pytest.fixture
def panel(world, tmp_path):
    layout_memory.use(tmp_path / "layout.json")
    world["ctrl"].save_source(SourceConfig("Mon", TransportKind.UDP))
    p = SourcesPanel(world["ctrl"])
    p.resize(1280, 720)
    p.show()
    p.sources.setCurrentRow(0)
    yield p
    layout_memory.use(None)


def test_follow_is_on_by_default_and_keeps_the_view_at_the_newest_line(world, panel):
    assert panel.follow_chk.isChecked()
    for i in range(400):
        world["ctrl"].raw.emit("Mon", f"0108 {i}\r\n")
    console = panel.console
    last = console.cursorRect(console.textCursor())  # la última línea escrita
    assert last.bottom() <= console.viewport().height() and console.verticalScrollBar().value() > 0


def test_follow_off_leaves_the_view_where_the_reader_put_it(world, panel):
    panel.follow_chk.setChecked(False)
    for i in range(400):
        world["ctrl"].raw.emit("Mon", f"0108 {i}\r\n")
    bar = panel.console.verticalScrollBar()
    bar.setValue(0)
    for i in range(50):
        world["ctrl"].raw.emit("Mon", f"0110 {i}\r\n")
    assert bar.value() == 0


def test_follow_setting_is_remembered_between_sessions(world, panel, tmp_path):
    panel.follow_chk.setChecked(False)
    layout_memory.save_all()
    layout_memory.use(tmp_path / "layout.json")  # relee el archivo guardado
    again = SourcesPanel(world["ctrl"])
    assert not again.follow_chk.isChecked()
