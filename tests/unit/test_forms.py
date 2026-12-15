"""Validación de formularios de log, trayectoria y mudLog (sin Qt)."""
from features.witsml_transmission.domain.capabilities import DataObjectCap
from features.witsml_transmission.domain.objects import Curve
from features.witsml_transmission.presentation.forms import (
    IntervalRow,
    LogForm,
    MudLogForm,
    StationRow,
    TrajectoryForm,
    parse_table,
)

LIMITS = DataObjectCap(max_data_nodes=3, max_data_points=6)
CURVES = [Curve("MD", "m"), Curve("ROP", "m/h")]


def test_parse_table_accepts_comma_semicolon_tab_and_skips_blank_lines():
    text = "100,1\n\n101;2\n102\t3\n"
    assert parse_table(text) == [["100", "1"], ["101", "2"], ["102", "3"]]


def test_parse_table_skips_header_row_when_it_is_not_numeric_or_time():
    assert parse_table("MD,ROP\n100,1") == [["100", "1"]]


def test_valid_depth_log_has_no_errors():
    form = LogForm("SWC-L1", "Log", CURVES, [["100", "1"], ["101", "2"]])
    assert form.errors(LIMITS) == []


def test_log_requires_uid_without_spaces_and_name():
    errors = LogForm("mal uid", "", CURVES, []).errors(LIMITS)
    assert any("UID" in e for e in errors) and any("nombre" in e.lower() for e in errors)


def test_log_rejects_duplicate_or_comma_mnemonics():
    assert LogForm("L", "n", [Curve("MD", "m"), Curve("MD", "m")], []).errors(LIMITS)
    assert LogForm("L", "n", [Curve("MD", "m"), Curve("A,B", "m")], []).errors(LIMITS)


def test_log_rows_must_match_curve_count():
    errors = LogForm("L", "n", CURVES, [["100"]]).errors(LIMITS)
    assert any("fila 1" in e.lower() for e in errors)


def test_depth_index_must_be_numeric_and_strictly_increasing():
    assert LogForm("L", "n", CURVES, [["a", "1"]]).errors(LIMITS)
    errors = LogForm("L", "n", CURVES, [["101", "1"], ["100", "2"]]).errors(LIMITS)
    assert any("creciente" in e for e in errors)


def test_time_index_must_be_iso_datetime():
    curves = [Curve("TIME", "", "date time"), Curve("ROP", "m/h")]
    ok = LogForm("L", "n", curves, [["2026-12-01T00:00:00Z", "1"]], time_index=True)
    bad = LogForm("L", "n", curves, [["ayer", "1"]], time_index=True)
    assert ok.errors(LIMITS) == [] and bad.errors(LIMITS)


def test_log_respects_server_limits():
    rows = [[str(100 + i), "1"] for i in range(4)]
    errors = LogForm("L", "n", CURVES, rows).errors(LIMITS)
    assert any("maxDataNodes" in e for e in errors)
    three = LogForm("L", "n", CURVES + [Curve("WOB", "klbf")], [[str(i), "1", "2"] for i in range(3)])
    assert any("maxDataPoints" in e for e in three.errors(LIMITS))


def test_log_xml_uses_index_type():
    form = LogForm("L", "n", CURVES, [["2026-12-01T00:00:00Z", "1"]], time_index=True)
    assert "<indexType>date time</indexType>" in form.to_xml("W", "B")


def test_trajectory_validation():
    good = TrajectoryForm("T", "Tray", [StationRow("S1", "100", incl="1", azi="45")])
    assert good.errors(LIMITS) == []
    bad = TrajectoryForm("T", "Tray", [StationRow("S1", "x"), StationRow("S1", "200", incl="190", azi="400")])
    text = " ".join(bad.errors(LIMITS))
    assert "MD" in text and "repetido" in text and "inclinación" in text and "azimut" in text


def test_trajectory_station_uids_are_generated_when_empty():
    form = TrajectoryForm("T", "Tray", [StationRow("", "100"), StationRow("", "200")])
    assert [s.uid for s in form.stations()] == ["S1", "S2"]


def test_mudlog_interval_top_must_be_above_bottom():
    assert MudLogForm("M", "Mud", [IntervalRow("G1", "100", "110")]).errors(LIMITS) == []
    assert MudLogForm("M", "Mud", [IntervalRow("G1", "110", "100")]).errors(LIMITS)
    assert MudLogForm("M", "Mud", [IntervalRow("G1", "100", "100")]).errors(LIMITS) == []


def test_generated_station_uids_skip_existing_ones():
    form = TrajectoryForm("T", "Tray", [StationRow("", "1500"), StationRow("", "1600")],
                          existing_uids=frozenset({"S1", "S2", "S3"}))
    assert [s.uid for s in form.stations()] == ["S4", "S5"]


def test_explicit_station_uid_that_exists_is_rejected():
    form = TrajectoryForm("T", "Tray", [StationRow("S2", "1500")], existing_uids=frozenset({"S2"}))
    assert any("ya existe" in e for e in form.errors(LIMITS))


def test_generated_interval_uids_skip_existing_ones():
    form = MudLogForm("M", "Mud", [IntervalRow("", "130", "140")], existing_uids=frozenset({"G1", "G2"}))
    assert [g.uid for g in form.intervals()] == ["G3"]
    clash = MudLogForm("M", "Mud", [IntervalRow("G1", "130", "140")], existing_uids=frozenset({"G1"}))
    assert any("ya existe" in e for e in clash.errors(LIMITS))


def test_curve_data_type_must_be_a_witsml_log_data_type():
    bad = LogForm("L", "n", [Curve("MD", "m"), Curve("ROP", "m/h", "dobule")], [])
    assert any("tipo de dato" in e.lower() for e in bad.errors(LIMITS))


def test_full_station_xml_follows_schema_order():
    from features.witsml_transmission.domain import objects as o
    xml = o.trajectory_xml("W", "B", "T", "S", [o.TrajectoryStation("S1", 100.0, "ft", tvd=99.0, incl=2.0, azi=45.0,
                                                                     disp_ns=1.0, disp_ew=2.0, vert_sect=2.2,
                                                                     dls=1.5, dls_uom="dega/100ft")])
    order = [tag for tag in ("<md", "<tvd", "<incl", "<azi", "<dispNs", "<dispEw", "<vertSect", "<dls") if tag in xml]
    assert order == ["<md", "<tvd", "<incl", "<azi", "<dispNs", "<dispEw", "<vertSect", "<dls"]
    assert sorted(order, key=xml.index) == order
    assert '<dispNs uom="ft">1.0</dispNs>' in xml and '<dls uom="dega/100ft">1.5</dls>' in xml


def test_trajectory_header_carries_vertical_section_azimuth():
    from features.witsml_transmission.domain import objects as o
    xml = o.trajectory_xml("W", "B", "T", "S", [o.TrajectoryStation("S1", 0.0)], azi_vert_sect=184.39)
    assert '<aziVertSect uom="dega">184.39</aziVertSect>' in xml
    assert xml.index("<aziVertSect") < xml.index("<trajectoryStation")
    form = TrajectoryForm("T", "S", [StationRow("", "0")], azi_vert_sect="184.39")
    assert "<aziVertSect" in form.to_xml("W", "B") and form.errors(LIMITS) == []
    assert any("sección vertical" in e for e in TrajectoryForm("T", "S", [StationRow("", "0")],
                                                               azi_vert_sect="400").errors(LIMITS))
