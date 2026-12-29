"""Auditoría L1 · Transmisión: pruebas de los hallazgos del lote."""
import statistics

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QHeaderView  # noqa: E402
from features.transmission.presentation.transmission_panel import (  # noqa: E402
    COL_SEND, COL_TREND, COL_VALUE, TransmissionPanel,
)
from features.wits0_ingestion.domain.sources import SourceConfig, TransportKind  # noqa: E402
from tests.ui.test_destinations_ui import PRINCIPAL, source, world  # noqa: E402,F401
from tests.ui.test_large_tables import CODES, N, big, timed  # noqa: E402
from tests.ui.test_wits0_panels import app  # noqa: E402,F401
from ui import layout_memory  # noqa: E402


def shown(w, width=1280, height=720):
    w["ctrl"].save_source(source(PRINCIPAL))
    p = TransmissionPanel(w["ctrl"])
    p.resize(width, height)
    p.show()
    p.select("Equipo")
    w["app"].processEvents()
    return p


def trend_share(p):
    t = p.channel_table
    return t.columnWidth(COL_TREND) / t.viewport().width()


@pytest.mark.parametrize("width,height", [(1280, 720), (1920, 1080)])
def test_trend_column_does_not_take_empty_space(world, width, height):
    p = shown(world, width, height)
    assert p.channel_table.rowCount() > 0
    assert trend_share(p) <= 1 / 3


def test_trend_column_saved_as_stretched_does_not_come_back_wide(world, tmp_path):
    """Un layout.json guardado cuando la columna se estiraba no debe devolver el hueco."""
    layout_memory.use(tmp_path / "layout.json")
    layout_memory._tracked.clear()
    try:
        old = shown(world, 1920, 1080)
        old.channel_table.horizontalHeader().setSectionResizeMode(COL_TREND, QHeaderView.ResizeMode.Stretch)
        world["app"].processEvents()
        layout_memory.save_all()
        layout_memory._tracked.clear()
        assert trend_share(shown(world, 1920, 1080)) <= 1 / 3
    finally:
        layout_memory.use(None)
        layout_memory._tracked.clear()


def median_ms(w, action):
    """Mediana de 5 ejecuciones, incluido el repintado pendiente."""
    return statistics.median(timed(w["app"], lambda: action(i)) for i in range(5)) * 1000


def test_each_action_with_200_channels_takes_under_100_ms(world):
    w = world
    p = big(w)
    w["ctrl"].save_source(SourceConfig("Segundo", TransportKind.UDP, port=1155, profile_name="Grande",
                                       destinations=[PRINCIPAL]))
    p.select("Equipo")
    frames = [{code: str(i) for code in CODES} for i in range(10)]
    for name in ("Equipo", "Segundo"):  # con historial de tendencia, como en operación
        for frame in frames:
            w["ctrl"].frame.emit(name, frame)
    w["app"].processEvents()
    names = [p.sources.item(r).data(Qt.ItemDataRole.UserRole) for r in range(p.sources.count())]
    rows = [names.index("Segundo"), names.index("Equipo")]

    switch = median_ms(w, lambda i: p.sources.setCurrentRow(rows[i % 2]))
    assert p.selected() == "Segundo" and p.channel_table.rowCount() == N
    states = (Qt.CheckState.Unchecked, Qt.CheckState.Checked)
    toggle = median_ms(w, lambda i: p.channel_table.item(5, COL_SEND).setCheckState(states[i % 2]))
    assert p.channel_table.item(5, COL_SEND).checkState() == Qt.CheckState.Unchecked
    live = median_ms(w, lambda i: w["ctrl"].frame.emit("Segundo", frames[i]))
    assert p.channel_table.item(5, COL_VALUE).text() == "4"

    print(f"\ncambiar fuente {switch:.1f} ms · alternar canal {toggle:.1f} ms · trama {live:.1f} ms")
    assert switch < 100 and toggle < 100 and live < 100
