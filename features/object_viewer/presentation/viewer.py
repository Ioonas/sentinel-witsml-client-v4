"""
Pestaña «Vista» del explorador: log, trayectoria o mudLog dibujados.

Barra: Curvas, Acercar, Alejar, Ver todo, Seguir, el tramo visible y Ampliar (dedica la pantalla
a la gráfica). Estados: leyendo (con filas leídas), error con Reintentar y mensaje.
"""
from typing import List, Optional

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QAction, QColor
from PySide6.QtWidgets import (
    QCheckBox, QHBoxLayout, QLabel, QMenu, QPushButton, QStackedLayout, QToolButton, QVBoxLayout, QWidget,
)

from features.object_viewer.domain.view_data import Interval, LogView
from features.object_viewer.presentation.views import LogTracksView, MudLogColumnView, _fmt_index, _pal
from features.witsml_transmission.presentation.growing_dialogs import SurveyPreview
from ui.icons import icon, icon_button


def _rows_text(n: int) -> str:
    return f"{n:,}".replace(",", " ")


class ObjectViewer(QWidget):
    curves_changed = Signal(list)
    retry = Signal()
    focus_toggled = Signal(bool)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 6, 0, 0)
        bar = QHBoxLayout()
        bar.setSpacing(4)
        self.curves_btn = QToolButton()
        icon_button(self.curves_btn, "columns-3", "Curvas · elige qué curvas se dibujan (también con clic en su nombre)")
        self.curves_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.curves_btn.setMenu(QMenu(self.curves_btn))
        self.zoom_in_btn, self.zoom_out_btn, self.fit_btn = QToolButton(), QToolButton(), QToolButton()
        icon_button(self.zoom_in_btn, "zoom-in", "Acercar · también con la rueda o la tecla +")
        icon_button(self.zoom_out_btn, "zoom-out", "Alejar · también con la rueda o la tecla −")
        icon_button(self.fit_btn, "unfold-vertical", "Ver todo · el log completo (doble clic o Inicio)")
        self.follow = QCheckBox("Seguir")
        self.follow.setToolTip("Seguir · vuelve a leer cada 10 s y muestra el último dato. Solo para objetos que crecen.")
        self.range_label = QLabel()
        self.range_label.setToolTip("Tramo que se ve ahora, del total del log")
        self.note = QLabel()
        self.note.setObjectName("Muted")
        self.focus_btn = QToolButton()
        icon_button(self.focus_btn, "maximize-2", "Ampliar · dedica la pantalla a la gráfica (oculta la carpeta)")
        self.focus_btn.setCheckable(True)
        for w in (self.curves_btn, self.zoom_in_btn, self.zoom_out_btn, self.fit_btn):
            bar.addWidget(w)
        bar.addSpacing(8)
        bar.addWidget(self.follow)
        bar.addSpacing(8)
        bar.addWidget(self.range_label)
        bar.addWidget(self.note, 1)
        bar.addWidget(self.focus_btn)
        root.addLayout(bar)

        body = QWidget()
        self._stack = QStackedLayout(body)
        # Página de estado: mensaje, avance de lectura o error con Reintentar.
        self.empty_page = QWidget()
        ev = QVBoxLayout(self.empty_page)
        ev.addStretch(1)
        self.empty = QLabel("Elige un log, trayectoria o mudLog para verlo.")
        self.empty.setObjectName("EmptyState")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setWordWrap(True)
        ev.addWidget(self.empty)
        self.retry_btn = QPushButton("Reintentar")
        self.retry_btn.setIcon(icon("rotate-ccw"))
        self.retry_btn.setToolTip("Reintentar · vuelve a leer el objeto del servidor")
        self.retry_btn.hide()
        ev.addWidget(self.retry_btn, 0, Qt.AlignmentFlag.AlignHCenter)
        ev.addStretch(1)
        self.log_view, self.survey_view, self.mud_view = LogTracksView(), SurveyPreview(), MudLogColumnView()
        for w in (self.empty_page, self.log_view, self.survey_view, self.mud_view):
            self._stack.addWidget(w)
        root.addWidget(body, 1)

        self.zoom_in_btn.clicked.connect(lambda: self.log_view.zoom(1.5))
        self.zoom_out_btn.clicked.connect(lambda: self.log_view.zoom(1 / 1.5))
        self.fit_btn.clicked.connect(self.log_view.fit)
        self.retry_btn.clicked.connect(self.retry.emit)
        self.focus_btn.toggled.connect(self._focus_changed)
        self.log_view.range_changed.connect(self._update_range)
        self.log_view.header_clicked.connect(lambda k, pos: self.track_menu(k).exec(pos))
        self._loading_name = ""
        self._set_log_tools(False)

    # ---- estado ----------------------------------------------------------------------------

    def current(self) -> QWidget:
        return self._stack.currentWidget()

    def _set_log_tools(self, on: bool) -> None:
        for w in (self.curves_btn, self.zoom_in_btn, self.zoom_out_btn, self.fit_btn, self.range_label):
            w.setVisible(on)

    def _set_follow_visible(self, on: bool) -> None:
        self.follow.setVisible(on)

    def _show_state(self, text: str, retry: bool = False) -> None:
        self.empty.setText(text)
        self.retry_btn.setVisible(retry)
        self.note.setText("")
        self._set_log_tools(False)
        self._set_follow_visible(False)  # sin datos dibujados no hay nada que seguir
        self._stack.setCurrentWidget(self.empty_page)

    def show_message(self, text: str) -> None:
        self._show_state(text)

    def show_loading(self, name: str) -> None:
        self._loading_name = name
        self._show_state(f"Leyendo {name}…")

    def show_progress(self, rows: int) -> None:
        if self.current() is self.empty_page and not self.retry_btn.isVisible():
            self.empty.setText(f"Leyendo {self._loading_name}… {_rows_text(rows)} filas")

    def show_error(self, text: str) -> None:
        self._show_state(f"No se pudo leer el objeto.\n{text}", retry=True)

    # ---- log -------------------------------------------------------------------------------

    def show_log(self, view: LogView, keep_range: bool = False) -> None:
        if not view.index or not view.tracks:
            self.show_message("Este log no tiene datos para dibujar.")
            return
        self.retry_btn.hide()
        self._set_log_tools(True)
        self._stack.setCurrentWidget(self.log_view)
        self._set_follow_visible(True)
        self.log_view.set_view(view, keep_range=keep_range)
        if keep_range and self.follow.isChecked():
            self.log_view.scroll_to_end()
        self._rebuild_curves(view.available, [t.mnemonic for t in view.tracks])
        self.note.setText(f"· {_rows_text(len(view.index))} filas"
                          + (" · solo las últimas 20 000" if view.truncated else ""))
        self._update_range()

    def _update_range(self) -> None:
        v = self.log_view.view
        if not v or not v.index:
            self.range_label.setText("")
            return
        a, b = self.log_view.visible_range()
        lo, hi = v.index[0], v.index[-1]
        span = b - a
        unit = "" if v.time_index else f" {v.index_unit}".rstrip()

        def r(x, y, s):
            if v.time_index:
                return f"{_fmt_index(x, True, s)} – {_fmt_index(y, True, s)}"
            digits = 0 if s >= 50 else 1 if s >= 5 else 2  # decimales según el tramo, no según el dato
            return f"{x:.{digits}f} – {y:.{digits}f}"

        whole = r(lo, hi, hi - lo)
        if abs(a - lo) < 1e-9 and abs(b - hi) < 1e-9:
            self.range_label.setText(f"{whole}{unit}")
        else:
            self.range_label.setText(f"{r(a, b, span)} de {whole}{unit}")

    def _shown(self) -> List[str]:
        return [t.mnemonic for t in self.log_view.view.tracks] if self.log_view.view else []

    def _rebuild_curves(self, available: List[str], shown: List[str]) -> None:
        menu = self.curves_btn.menu()
        menu.clear()
        for name in available:
            act = QAction(name, menu)
            act.setCheckable(True)
            act.setChecked(name in shown)
            act.triggered.connect(self._emit_curves)
            menu.addAction(act)

    def _emit_curves(self) -> None:
        chosen = [a.text() for a in self.curves_btn.menu().actions() if a.isChecked()]
        if chosen:
            self.curves_changed.emit(chosen)

    def track_menu(self, k: int) -> QMenu:
        """Menú del encabezado de una pista: quitarla o reemplazarla por otra curva."""
        shown = self._shown()
        menu = QMenu(self)
        if not (0 <= k < len(shown)):
            return menu
        name = shown[k]
        remove = menu.addAction(f"Quitar {name}")
        remove.setEnabled(len(shown) > 1)
        remove.triggered.connect(lambda: self.curves_changed.emit([c for c in shown if c != name]))
        others = [c for c in (self.log_view.view.available if self.log_view.view else []) if c not in shown]
        sub = menu.addMenu(f"Reemplazar {name} por")
        sub.setEnabled(bool(others))
        for other in others:
            act = sub.addAction(other)
            act.triggered.connect(lambda _=False, o=other: self.curves_changed.emit(
                [o if c == name else c for c in shown]))
        add = menu.addMenu("Agregar curva")
        add.setEnabled(bool(others))
        for other in others:
            act = add.addAction(other)
            act.triggered.connect(lambda _=False, o=other: self.curves_changed.emit(shown + [o]))
        return menu

    # ---- trayectoria y mudLog -----------------------------------------------------------------

    def show_trajectory(self, points, flagged, uom: str, md=None) -> None:
        if len(points) < 2:
            self.show_message("La trayectoria necesita al menos dos estaciones para dibujarse.")
            return
        self.survey_view.warn_color = QColor(_pal().warning_text)
        self.survey_view.set_points(points, uom, flagged, md=md)
        self.retry_btn.hide()
        self.note.setText(f"{len(points)} estaciones" + (f" · {len(flagged)} con dogleg alto" if flagged else "")
                          + " · ▲ cabezal ● fondo · pasa el cursor por una estación")
        self._set_log_tools(False)
        self._stack.setCurrentWidget(self.survey_view)
        self._set_follow_visible(True)

    def show_mudlog(self, intervals: List[Interval]) -> None:
        if not intervals:
            self.show_message("Este mudLog no tiene intervalos de geología.")
            return
        self.mud_view.set_intervals(intervals)
        self.retry_btn.hide()
        self.note.setText(f"{len(intervals)} intervalos · pasa el cursor para ver la litología")
        self._set_log_tools(False)
        self._stack.setCurrentWidget(self.mud_view)
        self._set_follow_visible(True)

    # ---- ampliar -----------------------------------------------------------------------------

    def _focus_changed(self, on: bool) -> None:
        self.focus_btn.setIcon(icon("minimize-2" if on else "maximize-2"))
        self.focus_btn.setToolTip("Reducir · vuelve a mostrar la carpeta" if on
                                  else "Ampliar · dedica la pantalla a la gráfica (oculta la carpeta)")
        self.focus_toggled.emit(on)
