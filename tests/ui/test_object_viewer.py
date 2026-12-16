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
    assert "Sandstone 80%" in text and "Shale 20%" in text and "100" in text and "grano fino" in text


def test_trajectory_and_empty_message(app):
    v = ObjectViewer()
    v.show_trajectory([(0, 0, 0, 0), (1, 2, 50, 2)], set(), "m")
    assert v.current() is v.survey_view
    v.show_message("Este log no tiene datos.")
    assert v.current() is v.empty and "no tiene datos" in v.empty.text()


def test_truncated_log_warns(app):
    v = ObjectViewer()
    view = _log()
    view.truncated = True
    v.show_log(view)
    assert "20 000" in v.note.text()
