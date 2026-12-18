"""Tablas con muchos canales: llenar, alternar y actualizar en vivo no crece con N² (antes, >1 s con 80)."""
import time

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QHeaderView, QTableWidget, QTableWidgetItem  # noqa: E402
from features.channel_mapping.domain.mapping import ChannelMapping, MappingProfile  # noqa: E402
from features.transmission.presentation.transmission_panel import TransmissionPanel  # noqa: E402
from features.wits0_ingestion.domain.sources import SourceConfig, TransportKind  # noqa: E402
from tests.ui.test_destinations_ui import PRINCIPAL, world  # noqa: E402,F401
from tests.ui.test_wits0_panels import app, spin  # noqa: E402,F401
from ui.tables import bulk_update  # noqa: E402

N = 200
CODES = [f"{r:02d}{i:02d}" for r in range(1, 30) for i in range(8, 40)][:N]


def big(w):
    chs = [ChannelMapping(code, f"C{code}", "m") for code in CODES if code != "0110"]
    w["ctrl"].put_profile(MappingProfile("Grande", "depth", "0110", "DMEA", "m", chs))
    w["ctrl"].save_profile_by_name("Grande")
    w["ctrl"].save_source(SourceConfig("Equipo", TransportKind.UDP, profile_name="Grande", destinations=[PRINCIPAL]))
    p = TransmissionPanel(w["ctrl"])
    p.resize(1280, 720)
    p.show()
    p.select("Equipo")
    return p


def timed(app, fn):
    start = time.perf_counter()
    fn()
    app.processEvents()
    return time.perf_counter() - start


def test_bulk_update_restores_fit_columns_and_fills_once(app):
    t = QTableWidget(0, 3)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    t.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
    with bulk_update(t):
        assert t.horizontalHeader().sectionResizeMode(0) == QHeaderView.ResizeMode.Interactive
        with bulk_update(t):  # anidado: no restaura antes de tiempo
            pass
        assert t.horizontalHeader().sectionResizeMode(0) == QHeaderView.ResizeMode.Interactive
        t.setRowCount(1)
        t.setItem(0, 0, QTableWidgetItem("un texto bastante largo"))
    assert t.horizontalHeader().sectionResizeMode(0) == QHeaderView.ResizeMode.ResizeToContents
    assert t.horizontalHeader().sectionResizeMode(2) == QHeaderView.ResizeMode.Stretch
    assert t.updatesEnabled()


def test_showing_toggling_and_live_frames_with_200_channels_are_fast(world):
    w = world
    p = big(w)
    assert p.channel_table.rowCount() == N
    assert timed(w["app"], p._show) < 0.5
    item = p.channel_table.item(5, 0)
    assert timed(w["app"], lambda: item.setCheckState(Qt.CheckState.Unchecked)) < 0.5
    assert "C" in w["ctrl"].source("Equipo").channels[0]
    frame = {code: "1.5" for code in CODES}
    assert timed(w["app"], lambda: w["ctrl"].frame.emit("Equipo", frame)) < 0.3
    assert timed(w["app"], p.check_all) < 0.5


def test_toggling_a_channel_keeps_the_scroll_position(world):
    w = world
    p = big(w)
    bar = p.channel_table.verticalScrollBar()
    bar.setValue(bar.maximum())
    keep = bar.value()
    p.channel_table.item(N - 3, 0).setCheckState(Qt.CheckState.Unchecked)
    w["app"].processEvents()
    assert abs(bar.value() - keep) <= 5  # no salta al principio de la tabla
    assert p.channel_table.item(N - 3, 0).checkState() == Qt.CheckState.Unchecked
