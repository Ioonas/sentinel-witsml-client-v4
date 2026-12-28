import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QStyleOptionViewItem, QTableWidget, QTableWidgetItem  # noqa: E402

from features.wits0_ingestion.domain.sources import SourceConfig, TransportKind  # noqa: E402
from features.wits0_ingestion.presentation.sources_panel import SourcesPanel  # noqa: E402
from features.wits0_ingestion.presentation.sparkline import SparklineDelegate, TrendHistory  # noqa: E402
from tests.ui.test_wits0_panels import app, env  # noqa: E402,F401


def test_history_keeps_60_numeric_values_per_code():
    h = TrendHistory()
    for i in range(70):
        h.add("A", {"0110": str(1000 + i), "0113": "x" if i % 2 else str(i)})
    assert len(h.values("A", "0110")) == 60 and h.values("A", "0110")[0] == 1010
    assert all(isinstance(v, float) for v in h.values("A", "0113")) and len(h.values("A", "0113")) == 35
    assert h.values("B", "0110") == [] and h.summary("A", "0110") == "Mín 1010 · Máx 1069 · 60 valores"
    h.clear("A")
    assert h.values("A", "0110") == []


@pytest.mark.parametrize("values", [[], [5.0], [float(i % 7) for i in range(60)], [3.0] * 10])
def test_delegate_paints_any_series(app, values):
    table = QTableWidget(1, 1)
    item = QTableWidgetItem()
    item.setData(Qt.ItemDataRole.UserRole, values)
    table.setItem(0, 0, item)
    delegate = SparklineDelegate(table)
    image = QImage(120, 24, QImage.Format.Format_ARGB32)
    image.fill(0)
    painter = QPainter(image)
    option = QStyleOptionViewItem()
    option.rect = image.rect()
    delegate.paint(painter, option, table.model().index(0, 0))
    painter.end()
    drawn = any(image.pixel(x, y) != 0 for x in range(120) for y in range(24))
    assert drawn == (len(values) >= 2)


def test_frame_table_shows_trend_column(env):
    app, port, wmls, ctrl, transports, store = env
    ctrl.save_source(SourceConfig("Mon", TransportKind.UDP))
    panel = SourcesPanel(ctrl)
    panel.sources.setCurrentRow(0)
    for i in range(5):
        panel._on_frame("Mon", {"0110": str(100 + i), "0113": "5"})
    model = panel.frame_model
    headers = [model.headerData(c, Qt.Orientation.Horizontal, Qt.ItemDataRole.DisplayRole) for c in range(model.columnCount())]
    assert headers == ["Código", "Mnemónico", "Valor", "Tendencia"]
    trend = model.index(0, 3)
    assert trend.data(Qt.ItemDataRole.UserRole) == [100.0, 101.0, 102.0, 103.0, 104.0]
    assert "Mín 100" in trend.data(Qt.ItemDataRole.ToolTipRole)
