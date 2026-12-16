from features.object_viewer.domain.view_data import (
    decimate, lith_color, log_view, mudlog_intervals, survey_points,
)
from features.witsml_transmission.domain.readers import LogData, Station, geology_intervals


def test_log_view_parses_values_and_ignores_nulls_in_scale():
    data = LogData(["MD", "ROP", "WOB", "SPP", "HKL", "TQ"], ["m", "m/h", "klbf", "psi", "klbf", "kft.lbf"],
                   [["100", "10", "", "x", "1", "2"], ["101", "30", "5", "7", "1", "2"]])
    view = log_view(data)
    assert view.index == [100.0, 101.0] and not view.time_index and view.index_name == "MD"
    assert [t.mnemonic for t in view.tracks] == ["ROP", "WOB", "SPP", "HKL"]  # 4 curvas por defecto
    rop, wob, spp = view.tracks[:3]
    assert (rop.lo, rop.hi) == (10.0, 30.0) and wob.values == [None, 5.0] and spp.values == [None, 7.0]


def test_log_view_selected_curves_and_time_index():
    data = LogData(["TIME", "ROP"], ["s", "m/h"],
                   [["2026-12-01T00:00:00.000Z", "1"], ["2026-12-01T00:00:10Z", "2"]])
    view = log_view(data, curves=["ROP"])
    assert view.time_index and view.index[1] - view.index[0] == 10.0
    assert [t.mnemonic for t in view.tracks] == ["ROP"]


def test_log_view_keeps_last_rows_when_too_many():
    data = LogData(["MD", "A"], ["m", ""], [[str(i), "1"] for i in range(25_000)])
    view = log_view(data, max_rows=20_000)
    assert view.truncated and len(view.index) == 20_000 and view.index[0] == 5000.0


def test_log_view_curve_with_all_nulls_has_no_scale():
    view = log_view(LogData(["MD", "A"], ["m", ""], [["1", ""], ["2", ""]]))
    assert view.tracks[0].lo is None and view.tracks[0].hi is None


def test_decimate_returns_at_most_one_segment_per_pixel():
    index = [float(i) for i in range(10_000)]
    values = [float(i % 7) for i in range(10_000)]
    out = decimate(index, values, 100)
    assert len(out) <= 100 and min(v for _, v, _ in out) == 0.0 and max(v for _, _, v in out) == 6.0


def test_decimate_keeps_gaps_as_none():
    out = decimate([0.0, 1.0, 2.0], [1.0, None, 3.0], 1000)
    assert out[1] == (1.0, None, None)


def test_survey_points_computes_missing_positions():
    st = [Station("s1", 0.0, {"md": "0", "incl": "0", "azi": "0"}),
          Station("s2", 100.0, {"md": "100", "incl": "10", "azi": "90"}),
          Station("s3", 130.0, {"md": "130", "incl": "25", "azi": "90"})]
    points, flagged = survey_points(st, "m")
    assert len(points) == 3 and points[2][1] > 0  # E/W positivo hacia el este
    assert 2 in flagged  # 15° en 30 m supera el límite de dogleg


def test_survey_points_uses_server_values_when_present():
    st = [Station("s1", 50.0, {"md": "50", "incl": "1", "azi": "0", "tvd": "49", "dispNs": "1",
                               "dispEw": "2", "vertSect": "3"})]
    assert survey_points(st, "m")[0] == [(1.0, 2.0, 49.0, 3.0)]


MUD = """<mudLogs xmlns="http://www.witsml.org/schemas/1series" version="1.4.1.1"><mudLog uid="M">
<geologyInterval uid="g1"><typeLithology>interpreted</typeLithology><mdTop uom="m">100</mdTop>
<mdBottom uom="m">110</mdBottom><lithology uid="l1"><type>Sandstone</type><lithPc uom="%">80</lithPc>
<description>grano fino; bien seleccionado</description></lithology><lithology uid="l2"><type>Shale</type>
<lithPc uom="%">20</lithPc></lithology></geologyInterval>
<geologyInterval uid="g2"><mdTop uom="m">110</mdTop><mdBottom uom="m">115</mdBottom>
<description>sin muestra</description></geologyInterval></mudLog></mudLogs>"""


def test_mudlog_intervals_with_and_without_lithology():
    first, second = mudlog_intervals(geology_intervals(MUD))
    assert (first.top, first.base) == (100.0, 110.0)
    assert first.lith == [("Sandstone", 80.0), ("Shale", 20.0)] and "bien seleccionado" in first.description
    assert second.lith == [] and second.description == "sin muestra"


def test_lith_colors():
    assert lith_color("Sandstone") != lith_color("Shale")
    assert lith_color("Desconocida") == lith_color("")


def test_log_view_sorts_decreasing_index():
    view = log_view(LogData(["MD", "A"], ["m", ""], [["3", "30"], ["2", "20"], ["1", "10"]]))
    assert view.index == [1.0, 2.0, 3.0] and view.tracks[0].values == [10.0, 20.0, 30.0]


def test_nice_ticks_round_depths_and_times():
    from features.object_viewer.domain.view_data import nice_ticks
    assert nice_ticks(2031.5, 3531.0) == [2200.0, 2400.0, 2600.0, 2800.0, 3000.0, 3200.0, 3400.0]
    assert nice_ticks(0.0, 1.0)[:3] == [0.0, 0.2, 0.4]
    ticks = nice_ticks(0.0, 7200.0, time_index=True)  # dos horas
    assert all(t % 900 == 0 for t in ticks) and 4 <= len(ticks) <= 9
    assert nice_ticks(5.0, 5.0) == [5.0]
