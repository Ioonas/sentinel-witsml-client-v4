"""Pistas de log y columna de mudLog dibujadas con QPainter, con los colores del tema."""
from bisect import bisect_left, bisect_right
from datetime import datetime
from typing import List, Optional, Tuple

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QApplication, QToolTip, QWidget

from features.object_viewer.domain.view_data import Interval, LogView, decimate, lith_color, nice_ticks
from ui.styles.tokens import palette_named

AXIS_W = 78
HEADER_H = 48


def _pal():
    app = QApplication.instance()
    return palette_named((app.property("theme_name") if app else None) or "dark")


def _fmt_index(value: float, time_index: bool, span: float = 0.0) -> str:
    if time_index:
        fmt = "%H:%M:%S" if span < 600 else "%H:%M" if span < 86400 else "%d/%m %H:%M"
        return datetime.fromtimestamp(value).strftime(fmt)
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _fmt(value: Optional[float]) -> str:
    if value is None:
        return "—"
    return f"{value:.4g}"


class LogTracksView(QWidget):
    """Índice hacia abajo, una pista por curva. Rueda: zoom alrededor del cursor. Arrastre: desplazar."""

    def __init__(self) -> None:
        super().__init__()
        self.view: Optional[LogView] = None
        self._range: Tuple[float, float] = (0.0, 1.0)
        self._drag: Optional[Tuple[float, float, float]] = None
        self.setMouseTracking(True)
        self.setMinimumHeight(260)
        self.setAccessibleName("Gráfica del log")

    # ---- datos y rango ---------------------------------------------------------------
    def set_view(self, view: LogView, keep_range: bool = False) -> None:
        old = self._range
        self.view = view
        if keep_range and self.view.index:
            self._range = old
            self._clamp()
        else:
            self.fit()
        self.update()

    def _full(self) -> Tuple[float, float]:
        idx = self.view.index if self.view else []
        return (min(idx), max(idx)) if idx else (0.0, 1.0)

    def fit(self) -> None:
        self._range = self._full()
        self.update()

    def visible_range(self) -> Tuple[float, float]:
        return self._range

    def _clamp(self) -> None:
        lo, hi = self._full()
        a, b = self._range
        span = min(b - a, hi - lo) or (hi - lo) or 1.0
        a = max(lo, min(a, hi - span))
        self._range = (a, a + span)

    def zoom(self, factor: float, center: Optional[float] = None) -> None:
        a, b = self._range
        c = (a + b) / 2 if center is None else center
        span = (b - a) / factor
        ratio = (c - a) / (b - a) if b > a else 0.5
        self._range = (c - span * ratio, c - span * ratio + span)
        self._clamp()
        self.update()

    def scroll_to_end(self) -> None:
        """Al seguir un log que crece, la ventana visible se desplaza al último dato."""
        lo, hi = self._full()
        span = self._range[1] - self._range[0]
        self._range = (max(lo, hi - span), hi)
        self.update()

    # ---- geometría --------------------------------------------------------------------
    def _header_h(self) -> int:
        return 2 * QFontMetrics(self.font()).height() + 10  # nombre y escala, crece con letra grande

    def _plot(self) -> QRectF:
        HEADER_H = self._header_h()
        return QRectF(AXIS_W, HEADER_H, max(10, self.width() - AXIS_W - 8), max(10, self.height() - HEADER_H - 8))

    def _y(self, value: float, plot: QRectF) -> float:
        a, b = self._range
        return plot.top() + (value - a) / ((b - a) or 1.0) * plot.height()

    def _value_at(self, y: float) -> float:
        plot = self._plot()
        a, b = self._range
        return a + (y - plot.top()) / plot.height() * (b - a)

    def text_at(self, index_value: float) -> str:
        """Índice y valores de cada pista en la fila más cercana: lo que muestra el tooltip."""
        if not self.view or not self.view.index:
            return ""
        idx = self.view.index
        i = min(range(max(0, bisect_left(idx, index_value) - 1), min(len(idx), bisect_left(idx, index_value) + 1)),
                key=lambda k: abs(idx[k] - index_value))
        head = f"{self.view.index_name}: {_fmt_index(idx[i], self.view.time_index)} {self.view.index_unit}".strip()
        lines = [head] + [f"{t.mnemonic}: {_fmt(t.values[i])} {t.unit if t.values[i] is not None else ''}".rstrip()
                          for t in self.view.tracks]
        return "\n".join(lines)

    # ---- interacción ------------------------------------------------------------------
    def wheelEvent(self, event) -> None:  # noqa: N802
        if not self.view:
            return
        factor = 1.25 if event.angleDelta().y() > 0 else 0.8
        self.zoom(factor, self._value_at(event.position().y()))

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag = (event.position().y(), *self._range)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        y = event.position().y()
        if self._drag:
            y0, a, b = self._drag
            shift = (y0 - y) / self._plot().height() * (b - a)
            self._range = (a + shift, b + shift)
            self._clamp()
            self.update()
        elif self._plot().contains(event.position()):
            QToolTip.showText(event.globalPosition().toPoint(), self.text_at(self._value_at(y)), self)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag = None

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        self.fit()

    # ---- dibujo -----------------------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = _pal()
        text, muted, grid = QColor(pal.text_primary), QColor(pal.text_secondary), QColor(pal.border_default)
        colors = [QColor(c) for c in (pal.focus, pal.warning_text, pal.success_text, pal.danger_text,
                                      "#C3A6E0", "#7FD3D6")]
        plot = self._plot()
        if not self.view or not self.view.index or not self.view.tracks:
            p.end()
            return
        n = len(self.view.tracks)
        width = plot.width() / n
        fm = QFontMetrics(self.font())
        a, b = self._range
        HEADER_H = self._header_h()
        # eje del índice con marcas redondas (1-2-5, o pasos de reloj)
        for value in nice_ticks(a, b, max(3, int(plot.height() // (fm.height() * 3))), self.view.time_index):
            y = self._y(value, plot)
            p.setPen(QPen(grid, 1, Qt.PenStyle.DotLine))
            p.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            p.setPen(muted)
            label = _fmt_index(value, self.view.time_index, b - a)
            p.drawText(QRectF(0, y - fm.height() / 2, AXIS_W - 6, fm.height()),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, label)
        p.setPen(muted)
        index_label = f"{self.view.index_name} ({self.view.index_unit})" if self.view.index_unit else self.view.index_name
        p.drawText(QRectF(0, 4, AXIS_W - 6, HEADER_H - 8), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom,
                   fm.elidedText(index_label, Qt.TextElideMode.ElideRight, AXIS_W - 6))
        idx = self.view.index
        i0, i1 = max(0, bisect_left(idx, a) - 1), min(len(idx), bisect_right(idx, b) + 1)
        for k, track in enumerate(self.view.tracks):
            color = colors[k % len(colors)]
            rect = QRectF(plot.left() + k * width, plot.top(), width, plot.height())
            p.setPen(grid)
            p.drawRect(rect)
            head = QRectF(rect.left() + 4, 2, width - 8, HEADER_H - 6)
            p.setPen(color)
            p.drawText(head, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                       fm.elidedText(f"{track.mnemonic} ({track.unit})" if track.unit else track.mnemonic,
                                     Qt.TextElideMode.ElideRight, int(head.width())))
            p.setPen(muted)
            scale = f"{_fmt(track.lo)}  —  {_fmt(track.hi)}" if track.lo is not None else "sin datos"
            p.drawText(head, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom,
                       fm.elidedText(scale, Qt.TextElideMode.ElideRight, int(head.width())))
            if track.lo is None:
                continue
            span = (track.hi - track.lo) or 1.0
            pad = 6

            def x_of(v: float) -> float:
                return rect.left() + pad + (v - track.lo) / span * (rect.width() - 2 * pad)

            p.save()
            p.setClipRect(rect)
            p.setPen(QPen(color, 1.4))
            prev = None
            for y_val, vmin, vmax in decimate(idx[i0:i1], track.values[i0:i1], int(plot.height())):
                if vmin is None:
                    prev = None
                    continue
                y = self._y(y_val, plot)
                if vmax != vmin:
                    p.drawLine(QPointF(x_of(vmin), y), QPointF(x_of(vmax), y))
                point = QPointF(x_of((vmin + vmax) / 2), y)
                if prev is not None:
                    p.drawLine(prev, point)
                prev = point
            p.restore()
        p.end()


class MudLogColumnView(QWidget):
    """Columna de intervalos por profundidad, coloreada por litología; la descripción va a la derecha."""

    def __init__(self) -> None:
        super().__init__()
        self.intervals: List[Interval] = []
        self.setMouseTracking(True)
        self.setMinimumHeight(260)
        self.setAccessibleName("Columna litológica del mudLog")

    def set_intervals(self, intervals: List[Interval]) -> None:
        self.intervals = list(intervals)
        self.update()

    def interval_text(self, i: int) -> str:
        iv = self.intervals[i]
        parts = [f"{_fmt(iv.top)} – {_fmt(iv.base)}"]
        parts += [f"{kind or 'Sin tipo'} {pct:g}%" for kind, pct in iv.lith] or ["Sin litología"]
        if iv.description:
            parts.append(iv.description)
        return "\n".join(parts)

    def _geometry(self):
        top = min(i.top for i in self.intervals)
        base = max(i.base for i in self.intervals)
        rect = QRectF(AXIS_W, 12, 120, max(10, self.height() - 24))
        return top, (base - top) or 1.0, rect

    def _index_at(self, y: float) -> Optional[int]:
        if not self.intervals:
            return None
        top, span, rect = self._geometry()
        depth = top + (y - rect.top()) / rect.height() * span
        return next((k for k, iv in enumerate(self.intervals) if iv.top <= depth <= iv.base), None)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        k = self._index_at(event.position().y())
        if k is not None:
            QToolTip.showText(event.globalPosition().toPoint(), self.interval_text(k), self)

    def paintEvent(self, event) -> None:  # noqa: N802
        if not self.intervals:
            return
        p = QPainter(self)
        pal = _pal()
        muted, grid, text = QColor(pal.text_secondary), QColor(pal.border_default), QColor(pal.text_primary)
        top, span, rect = self._geometry()
        fm = QFontMetrics(self.font())

        def y_of(d: float) -> float:
            return rect.top() + (d - top) / span * rect.height()

        for d in nice_ticks(top, top + span, max(3, int(rect.height() // (fm.height() * 3)))):
            y = y_of(d)
            p.setPen(muted)
            p.drawText(QRectF(0, y - fm.height() / 2, AXIS_W - 6, fm.height()),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, _fmt(d))
        for iv in self.intervals:
            y1, y2 = y_of(iv.top), y_of(iv.base)
            x = rect.left()
            shares = iv.lith or [("", 100.0)]
            total = sum(pct for _, pct in shares) or 100.0
            for kind, pct in shares:
                w = rect.width() * pct / total
                p.fillRect(QRectF(x, y1, w, max(1.0, y2 - y1)), QColor(lith_color(kind)))
                x += w
            p.setPen(grid)
            p.drawRect(QRectF(rect.left(), y1, rect.width(), max(1.0, y2 - y1)))
            label = ", ".join(f"{kind} {pct:g}%" for kind, pct in iv.lith) or "Sin litología"
            if iv.description:
                label += f" · {iv.description}"
            if y2 - y1 >= fm.height():
                p.setPen(text)
                avail = self.width() - rect.right() - 16
                p.drawText(QRectF(rect.right() + 10, y1, avail, y2 - y1),
                           Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                           fm.elidedText(label, Qt.TextElideMode.ElideRight, int(avail)))
        p.end()
