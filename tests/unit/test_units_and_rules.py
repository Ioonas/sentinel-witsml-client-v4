"""Reglas de creación verificadas contra los XSD de escritura y el DataStore (14-dic-2026)."""
from features.witsml_transmission.domain import units
from features.witsml_transmission.domain.capabilities import DataObjectCap
from features.witsml_transmission.domain.objects import Curve, log_xml
from features.witsml_transmission.presentation.forms import (
    IntervalRow,
    LogForm,
    MudLogForm,
    StationRow,
    TrajectoryForm,
    time_zone_error,
)

LIMITS = DataObjectCap(10000, 920000)


def test_unit_catalog_follows_the_official_dictionary():
    assert units.is_valid("m") and units.is_valid("gAPI") and units.is_valid("klbf")
    assert not units.is_valid("metros") and not units.is_valid("deg") and not units.is_valid("ft/hr")
    assert units.quantity("ft") == "length"
    assert units.is_deprecated("cu ft") and not units.is_valid("cu ft")
    assert "m" in units.length_units() and "ft" in units.length_units()


def test_time_zone_format():
    for ok in ("-06:00", "+05:30", "Z", ""):
        assert time_zone_error(ok) == "", ok
    for bad in ("CST", "-6:00", "+24:00", "UTC-06:00"):
        assert time_zone_error(bad), bad


def test_depth_index_unit_must_be_a_length_unit():
    form = LogForm("L", "n", [Curve("MD", "s"), Curve("ROP", "m/h")], [])
    assert any("longitud" in e for e in form.errors(LIMITS))


def test_curve_units_must_exist_in_dictionary():
    form = LogForm("L", "n", [Curve("MD", "m"), Curve("ROP", "ft/hr")], [])
    assert any("ft/hr" in e for e in form.errors(LIMITS))
    assert LogForm("L", "n", [Curve("MD", "m"), Curve("FLAG", "", "string")], []).errors(LIMITS) == []


def test_index_curve_type_matches_index_kind():
    depth = LogForm("L", "n", [Curve("MD", "m", "string")], [])
    assert any("curva índice" in e.lower() for e in depth.errors(LIMITS))
    time = LogForm("L", "n", [Curve("TIME", "", "double")], [], time_index=True)
    assert any("date time" in e for e in time.errors(LIMITS))
    assert LogForm("L", "n", [Curve("TIME", "", "date time")], [], time_index=True).errors(LIMITS) == []


def test_mnemonic_with_space_gets_a_valid_curve_uid():
    xml = log_xml("W", "B", "L", "n", ("MD", "m"), [Curve("MD", "m"), Curve("RO P", "m/h")], [])
    assert 'uid="RO_P"' in xml and "<mnemonic>RO P</mnemonic>" in xml


def test_trajectory_station_type_is_sent_and_validated():
    form = TrajectoryForm("T", "t", [StationRow("", "0", type_traj_station="tie in point")])
    assert form.stations()[0].type_traj_station == "tie in point"
    assert "<typeTrajStation>tie in point</typeTrajStation>" in form.to_xml("W", "B")
    bad = TrajectoryForm("T", "t", [StationRow("", "0", type_traj_station="survey")])
    assert any("tipo de estación" in e for e in bad.errors(LIMITS))


def test_trajectory_md_unit_must_be_length():
    assert any("longitud" in e for e in TrajectoryForm("T", "t", [], md_uom="s").errors(LIMITS))


def test_mudlog_lithology_source():
    form = MudLogForm("M", "m", [IntervalRow("", "1", "2", source="cuttings")])
    assert "<typeLithology>cuttings</typeLithology>" in form.to_xml("W", "B")
    bad = MudLogForm("M", "m", [IntervalRow("", "1", "2", source="lab")])
    assert any("fuente" in e for e in bad.errors(LIMITS))
