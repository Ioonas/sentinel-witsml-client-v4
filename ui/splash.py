"""
Pantalla de inicio: anillo que gira, nombre, versión y el paso de carga real.

Como la del cliente anterior (540×320, sin marco, centrada) pero dibujada con QPainter: no carga
QtWebEngine, que tarda y pesa más que la propia app. Dura lo que tarda en cargar, con un mínimo
para que no parpadee.
"""
import time
from typing import Callable, Optional

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QApplication, QWidget

from shared.app_metadata import APP_VERSION
from ui.styles.tokens import DARK, LIGHT

MIN_SECONDS = 1.2
SIZE = (540, 320)


class Splash(QWidget):
    def __init__(self, theme: str = "dark", clock: Callable[[], float] = time.monotonic) -> None:
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.SplashScreen
                         | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(*SIZE)
        self.palette_ = LIGHT if theme == "light" else DARK
        self._clock = clock
        self._shown_at = clock()
        self.step = "Iniciando…"
        self.angle = 0
        self.phase = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)
        self._timer.start()
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            geo = screen.availableGeometry()
            self.move(geo.x() + (geo.width() - SIZE[0]) // 2, geo.y() + (geo.height() - SIZE[1]) // 2)

    def set_step(self, text: str) -> None:
        """Paso de carga visible (se pinta en el acto aunque el hilo siga ocupado)."""
        self.step = text
        self.repaint()
        app = QApplication.instance()
        if app is not None:
            app.processEvents()

    def _tick(self) -> None:
        self.angle = (self.angle + 6) % 360
        self.phase = (self.phase + 0.012) % 1.0
        self.update()

    def remaining(self) -> float:
        return max(0.0, MIN_SECONDS - (self._clock() - self._shown_at))

    def finish(self, window: Optional[QWidget] = None, then: Optional[Callable[[], None]] = None) -> None:
        """Cierra al cumplirse el mínimo; muestra la ventana y luego llama a `then`."""
        def close() -> None:
            self._timer.stop()
            if window is not None:
                window.show()
                window.raise_()
            self.close()
            if then is not None:
                then()
        QTimer.singleShot(int(self.remaining() * 1000), close)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = self.palette_
        g = QPainter(self)
        g.setRenderHint(QPainter.RenderHint.Antialiasing)
        frame = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(frame, 8, 8)
        g.fillPath(path, QColor(p.bg_canvas))
        g.setPen(QPen(QColor(p.border_default), 1))
        g.drawPath(path)

        cx = self.width() / 2
        ring = QRectF(cx - 36, 52, 72, 72)
        g.setPen(QPen(QColor(p.border_default), 3))
        g.drawEllipse(ring)
        arc = QPen(QColor(p.focus), 3)
        arc.setCapStyle(Qt.PenCapStyle.RoundCap)
        g.setPen(arc)
        g.drawArc(ring, int(-self.angle * 16), 90 * 16)

        title = QFont(self.font())
        title.setPointSizeF(20)
        title.setBold(True)
        title.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.5)
        g.setFont(title)
        g.setPen(QColor(p.text_primary))
        g.drawText(QRectF(0, 140, self.width(), 34), Qt.AlignmentFlag.AlignCenter, "SENTINEL")
        sub = QFont(self.font())
        sub.setPointSizeF(9)
        sub.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 2)
        g.setFont(sub)
        g.setPen(QColor(p.focus))
        g.drawText(QRectF(0, 176, self.width(), 20), Qt.AlignmentFlag.AlignCenter,
                   f"WITS0 / WITSML CLIENT · {APP_VERSION}")

        bar = QRectF(cx - 110, 216, 220, 4)
        track = QPainterPath()
        track.addRoundedRect(bar, 2, 2)
        g.fillPath(track, QColor(p.bg_elevated))
        g.save()
        g.setClipPath(track)
        width = bar.width() * 0.45
        x = bar.left() - width + (bar.width() + width) * self.phase
        chunk = QPainterPath()
        chunk.addRoundedRect(QRectF(x, bar.top(), width, bar.height()), 2, 2)
        g.fillPath(chunk, QColor(p.focus))
        g.restore()

        step = QFont(self.font())
        step.setPointSizeF(9)
        g.setFont(step)
        g.setPen(QColor(p.text_secondary))
        g.drawText(QRectF(24, 236, self.width() - 48, 40), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                   self.step)
        g.end()
