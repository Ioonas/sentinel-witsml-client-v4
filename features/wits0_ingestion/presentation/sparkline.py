"""Tendencia por código: historial de los últimos valores y su micrográfica en una celda."""
from collections import defaultdict, deque
from typing import Deque, Dict, List

from PySide6.QtCore import QPointF, Qt

from features.channel_mapping.domain.mapping import wits_value
from PySide6.QtGui import QPainter, QPalette, QPen
from PySide6.QtWidgets import QStyledItemDelegate

MAX_POINTS = 60


def _number(text):
    # Los nulos WITS (-999.25) no se grafican: son huecos, no valores.
    return wits_value(str(text).strip().replace(",", ".")) if text is not None else None


class TrendHistory:
    """Últimos MAX_POINTS valores numéricos por fuente y código (los textos se ignoran)."""

    def __init__(self, max_points: int = MAX_POINTS) -> None:
        self._max = max_points
        self._data: Dict[str, Dict[str, Deque[float]]] = defaultdict(dict)

    def add(self, source: str, frame: Dict[str, str]) -> None:
        series = self._data[source]
        for code, text in frame.items():
            value = _number(text)
            if value is not None:
                series.setdefault(code, deque(maxlen=self._max)).append(value)

    def values(self, source: str, code: str) -> List[float]:
        return list(self._data.get(source, {}).get(code, ()))

    def has_values(self, source: str, code: str) -> bool:
        return bool(self._data.get(source, {}).get(code))

    def summary(self, source: str, code: str) -> str:
        values = self.values(source, code)
        if not values:
            return "Sin valores numéricos."
        return f"Mín {min(values):g} · Máx {max(values):g} · {len(values)} valores"

    def clear(self, source: str) -> None:
        self._data.pop(source, None)


class SparklineDelegate(QStyledItemDelegate):
    """Dibuja la lista de valores de Qt.UserRole como una línea; el último punto, resaltado."""

    def paint(self, painter: QPainter, option, index) -> None:
        values = index.data(Qt.ItemDataRole.UserRole) or []
        if len(values) < 2:
            return
        rect = option.rect.adjusted(4, 4, -4, -4)
        lo, hi = min(values), max(values)
        span = (hi - lo) or 1.0
        step = rect.width() / (len(values) - 1)
        points = [QPointF(rect.left() + i * step,
                          rect.bottom() - ((v - lo) / span if hi != lo else 0.5) * rect.height())
                  for i, v in enumerate(values)]
        color = option.palette.color(QPalette.ColorRole.Highlight)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(color, 1.5))
        painter.drawPolyline(points)
        painter.setBrush(color)
        painter.drawEllipse(points[-1], 2.0, 2.0)
        painter.restore()
