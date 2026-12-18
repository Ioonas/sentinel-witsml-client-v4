import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication  # noqa: E402

from features.object_viewer.domain.view_data import Interval, log_view  # noqa: E402
from features.object_viewer.presentation.viewer import ObjectViewer  # noqa: E402
from features.witsml_transmission.domain.readers import LogData  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _log(n=200):
    return log_view(LogData(["MD", "ROP", "WOB"], ["m", "m/h", "klbf"],
                            [[str(1000 + i), str(i % 50), "" if i % 10 == 0 else "3"] for i in range(n)]))


def test_show_log_draws_requested_tracks_and_zooms(app):
    v = ObjectViewer()
    v.resize(800, 500)
    v.show_log(_log())
    v.grab()  # pinta sin errores
    assert v.current() is v.log_view and [t.mnemonic for t in v.log_view.view.tracks] == ["ROP", "WOB"]
    lo, hi = v.log_view.visible_range()
    assert (lo, hi) == (1000.0, 1199.0)
    v.log_view.zoom(2)
    lo2, hi2 = v.log_view.visible_range()
    assert hi2 - lo2 == pytest.approx((hi - lo) / 2)
    v.log_view.fit()
    assert v.log_view.visible_range() == (1000.0, 1199.0)


def test_curve_menu_emits_selection(app):
    v = ObjectViewer()
    v.show_log(_log())
    got = []
    v.curves_changed.connect(got.append)
    rop = next(a for a in v.curves_btn.menu().actions() if a.text() == "ROP")
    rop.trigger()  # desmarca ROP
    assert got[-1] == ["WOB"]


def test_log_tooltip_reports_values_at_index(app):
    v = ObjectViewer()
    v.show_log(_log())
    text = v.log_view.text_at(1010.0)
    assert "1010" in text and "ROP" in text and "WOB: —" in text  # 1010 es hueco en WOB


def test_mudlog_column_tooltip(app):
    v = ObjectViewer()
    v.resize(600, 400)
    v.show_mudlog([Interval(100, 110, [("Sandstone", 80.0), ("Shale", 20.0)], "grano fino"),
                   Interval(110, 115, [], "sin muestra")])
    v.grab()
    assert v.current() is v.mud_view
    text = v.mud_view.interval_text(0)
    assert "Arenisca 80%" in text and "Lutita 20%" in text and "100" in text and "grano fino" in text  # en español


def test_trajectory_and_empty_message(app):
    v = ObjectViewer()
    v.show_trajectory([(0, 0, 0, 0), (1, 2, 50, 2)], set(), "m")
    assert v.current() is v.survey_view
    v.show_message("Este log no tiene datos.")
    assert v.current() is v.empty_page and "no tiene datos" in v.empty.text()


def test_truncated_log_warns(app):
    v = ObjectViewer()
    view = _log()
    view.truncated = True
    v.show_log(view)
    assert "20 000" in v.note.text()


# ---- interacción del visor ---------------------------------------------------------------

def test_readout_follows_the_cursor_and_marks_gaps(app):
    v = ObjectViewer()
    v.resize(800, 500)
    v.show_log(_log())
    v.log_view.set_cursor(1010.0)
    assert v.log_view.readout() == {"index": "1010", "ROP": "10", "WOB": "—"}
    v.grab()  # dibuja la línea del cursor sin errores
    v.log_view.set_cursor(None)
    assert v.log_view.readout() == {}


def test_range_label_reports_what_is_visible(app):
    v = ObjectViewer()
    v.show_log(_log())
    assert "1000 – 1199" in v.range_label.text()
    v.log_view.zoom(2)
    assert "de 1000 – 1199" in v.range_label.text() and v.range_label.text() != "1000 – 1199 m"
    assert "." not in v.range_label.text().split(" de ")[0]  # tramo de 100 m: sin decimales


def test_keyboard_zoom_pan_and_fit(app):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    v = ObjectViewer()
    v.resize(800, 500)
    v.show_log(_log())
    full = v.log_view.visible_range()
    QTest.keyClick(v.log_view, Qt.Key.Key_Plus)
    zoomed = v.log_view.visible_range()
    assert zoomed[1] - zoomed[0] < full[1] - full[0]
    QTest.keyClick(v.log_view, Qt.Key.Key_PageDown)
    assert v.log_view.visible_range()[0] > zoomed[0]
    QTest.keyClick(v.log_view, Qt.Key.Key_End)
    assert v.log_view.visible_range()[1] == full[1]
    QTest.keyClick(v.log_view, Qt.Key.Key_Home)
    assert v.log_view.visible_range() == full


def test_error_state_offers_retry(app):
    v = ObjectViewer()
    asked = []
    v.retry.connect(lambda: asked.append(True))
    v.show_error("Tiempo de espera agotado")
    assert v.current() is v.empty_page and "Tiempo de espera" in v.empty.text() and v.retry_btn.isVisibleTo(v)
    v.retry_btn.click()
    assert asked == [True]
    assert not v.follow.isVisibleTo(v)
    v.show_message("x")
    assert not v.retry_btn.isVisibleTo(v)


def test_progress_while_reading(app):
    v = ObjectViewer()
    v.show_loading("Tiempo real")
    v.show_progress(12000)
    assert "12 000" in v.empty.text() and "Tiempo real" in v.empty.text()


def test_track_header_menu_removes_or_replaces_a_curve(app):
    v = ObjectViewer()
    v.resize(800, 500)
    view = log_view(__import__("features.witsml_transmission.domain.readers", fromlist=["LogData"]).LogData(
        ["MD", "A", "B", "C"], ["m", "", "", ""], [["1", "1", "2", "3"], ["2", "1", "2", "3"]]), curves=["A", "B"])
    v.show_log(view)
    got = []
    v.curves_changed.connect(got.append)
    menu = v.track_menu(0)
    assert [a.text() for a in menu.actions()][:1] == ["Quitar A"]
    replace = next(a for a in menu.actions() if a.menu()).menu()
    next(a for a in replace.actions() if a.text() == "C").trigger()
    assert got[-1] == ["C", "B"]
    v.track_menu(1).actions()[0].trigger()
    assert got[-1] == ["A"]


def test_fit_and_focus_icons_are_distinct(app):
    v = ObjectViewer()
    assert v.fit_btn.toolTip().startswith("Ver todo") and v.focus_btn.toolTip().startswith("Ampliar")
    assert v.focus_btn.isCheckable()
