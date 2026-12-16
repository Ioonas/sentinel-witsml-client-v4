"""Pestaña «Vista» del explorador: log, trayectoria o mudLog dibujados, con zoom, curvas y «Seguir»."""
from typing import List

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QCheckBox, QHBoxLayout, QLabel, QMenu, QStackedLayout, QToolButton, QVBoxLayout, QWidget,
)

from features.object_viewer.domain.view_data import Interval, LogView
from features.object_viewer.presentation.views import LogTracksView, MudLogColumnView
from features.witsml_transmission.presentation.growing_dialogs import SurveyPreview
from ui.icons import icon_button


class ObjectViewer(QWidget):
    curves_changed = Signal(list)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 6, 0, 0)
        bar = QHBoxLayout()
        self.curves_btn = QToolButton()
        icon_button(self.curves_btn, "columns-3", "Curvas · elige qué curvas se dibujan")
        self.curves_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.curves_btn.setMenu(QMenu(self.curves_btn))
        self.zoom_in_btn, self.zoom_out_btn, self.fit_btn = QToolButton(), QToolButton(), QToolButton()
        icon_button(self.zoom_in_btn, "zoom-in", "Acercar · también con la rueda del ratón")
        icon_button(self.zoom_out_btn, "zoom-out", "Alejar · también con la rueda del ratón")
        icon_button(self.fit_btn, "maximize-2", "Ver todo · también con doble clic en la gráfica")
        self.follow = QCheckBox("Seguir")
        self.follow.setToolTip("Seguir · vuelve a leer cada 10 s y muestra el último dato. Solo para objetos que crecen.")
        self.note = QLabel()
        self.note.setObjectName("Muted")
        for w in (self.curves_btn, self.zoom_in_btn, self.zoom_out_btn, self.fit_btn):
            bar.addWidget(w)
        bar.addSpacing(8)
        bar.addWidget(self.follow)
        bar.addSpacing(8)
        bar.addWidget(self.note, 1)
        root.addLayout(bar)
        body = QWidget()
        self._stack = QStackedLayout(body)
        self.empty = QLabel("Elige un log, trayectoria o mudLog para verlo.")
        self.empty.setObjectName("EmptyState")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setWordWrap(True)
        self.log_view, self.survey_view, self.mud_view = LogTracksView(), SurveyPreview(), MudLogColumnView()
        for w in (self.empty, self.log_view, self.survey_view, self.mud_view):
            self._stack.addWidget(w)
        root.addWidget(body, 1)
        self.zoom_in_btn.clicked.connect(lambda: self.log_view.zoom(1.5))
        self.zoom_out_btn.clicked.connect(lambda: self.log_view.zoom(1 / 1.5))
        self.fit_btn.clicked.connect(self.log_view.fit)
        self._set_log_tools(False)

    def current(self) -> QWidget:
        return self._stack.currentWidget()

    def _set_log_tools(self, on: bool) -> None:
        for w in (self.curves_btn, self.zoom_in_btn, self.zoom_out_btn, self.fit_btn):
            w.setVisible(on)

    def show_message(self, text: str) -> None:
        self.empty.setText(text)
        self.note.setText("")
        self._set_log_tools(False)
        self._stack.setCurrentWidget(self.empty)

    def show_log(self, view: LogView, keep_range: bool = False) -> None:
        if not view.index or not view.tracks:
            self.show_message("Este log no tiene datos para dibujar.")
            return
        self.log_view.set_view(view, keep_range=keep_range)
        if keep_range and self.follow.isChecked():
            self.log_view.scroll_to_end()
        self._rebuild_curves(view.available, [t.mnemonic for t in view.tracks])
        self.note.setText(f"{len(view.index):,} filas".replace(",", " ")
                          + (" · solo las últimas 20 000 filas" if view.truncated else "")
                          + " · rueda: zoom · arrastre: desplazar")
        self._set_log_tools(True)
        self._stack.setCurrentWidget(self.log_view)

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

    def show_trajectory(self, points, flagged, uom: str) -> None:
        if len(points) < 2:
            self.show_message("La trayectoria necesita al menos dos estaciones para dibujarse.")
            return
        from features.object_viewer.presentation.views import _pal
        from PySide6.QtGui import QColor
        self.survey_view.warn_color = QColor(_pal().warning_text)
        self.survey_view.set_points(points, uom, flagged)
        self.note.setText(f"{len(points)} estaciones" + (f" · {len(flagged)} con dogleg alto" if flagged else ""))
        self._set_log_tools(False)
        self._stack.setCurrentWidget(self.survey_view)

    def show_mudlog(self, intervals: List[Interval]) -> None:
        if not intervals:
            self.show_message("Este mudLog no tiene intervalos de geología.")
            return
        self.mud_view.set_intervals(intervals)
        self.note.setText(f"{len(intervals)} intervalos · pasa el cursor para ver la litología")
        self._set_log_tools(False)
        self._stack.setCurrentWidget(self.mud_view)
