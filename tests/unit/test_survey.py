import math

import pytest

from features.witsml_transmission.domain.survey import SurveyRow, minimum_curvature, survey_findings


def rows(*triples, **kw):
    return [SurveyRow(md, inc, azi, **kw) for md, inc, azi in triples]


def test_vertical_hole_keeps_tvd_equal_to_md():
    out = minimum_curvature(rows((0, 0, 0), (100, 0, 0), (250, 0, 0)), "m")
    assert [r.tvd for r in out] == [0, 100, 250]
    assert all(r.ns == 0 and r.ew == 0 and r.dls == 0 for r in out)


def test_known_build_arc():
    out = minimum_curvature(rows((0, 0, 90), (100, 30, 90)), "m")
    radius = 100 / math.radians(30)
    assert out[1].tvd == pytest.approx(radius * math.sin(math.radians(30)), abs=1e-3)  # 95.493
    assert out[1].ew == pytest.approx(radius * (1 - math.cos(math.radians(30))), abs=1e-3)
    assert out[1].ns == pytest.approx(0, abs=1e-9)
    assert out[1].dls == pytest.approx(9.0, abs=1e-6)  # 30° en 100 m → 9°/30 m


def test_dls_in_feet_uses_100ft_course():
    out = minimum_curvature(rows((0, 0, 0), (100, 10, 0)), "ft")
    assert out[1].dls == pytest.approx(10.0, abs=1e-6)


def test_azimuth_crossing_north_is_a_small_turn():
    out = minimum_curvature(rows((1000, 45, 359), (1030, 45, 1)), "m")
    assert out[1].dls < 2


def test_imported_values_are_kept_and_computed_ones_marked():
    data = [SurveyRow(0, 0, 0, tvd=0, ns=0, ew=0), SurveyRow(100, 30, 90, tvd=95.0), SurveyRow(200, 30, 90)]
    out = minimum_curvature(data, "m")
    assert out[1].tvd == 95.0 and "tvd" not in out[1].computed and "ns" in out[1].computed
    assert out[2].tvd == pytest.approx(95.0 + 100 * math.cos(math.radians(30)), abs=1e-6)
    assert {"tvd", "ns", "ew", "dls", "vsec"} <= out[2].computed


def test_first_station_without_tvd_is_assumed_vertical_from_surface():
    out = minimum_curvature(rows((500, 0, 0), (530, 3, 45)), "m")
    assert out[0].tvd == 500 and "tvd" in out[0].computed


def test_tie_in_point_offsets_the_new_stations():
    tie = SurveyRow(1000, 10, 45, tvd=990.0, ns=50.0, ew=50.0)
    out = minimum_curvature(rows((1030, 10, 45)), "m", tie_in=tie)
    assert out[0].tvd == pytest.approx(990 + 30 * math.cos(math.radians(10)), abs=1e-6)
    assert out[0].ns > 50 and out[0].ew > 50


def test_vertical_section_along_closure_azimuth():
    out = minimum_curvature(rows((0, 0, 0), (100, 30, 90), (200, 30, 90)), "m")
    assert out[-1].vsec == pytest.approx(math.hypot(out[-1].ns, out[-1].ew), abs=1e-6)


def errors_and_warnings(data, uom="m", **kw):
    return survey_findings(minimum_curvature(data, uom, tie_in=kw.pop("tie_in", None)), uom, **kw)


@pytest.mark.parametrize("data,needle", [
    (rows((0, 0, 0), (100, 0, 0), (100, 1, 0)), "md"),
    (rows((0, 0, 0), (100, 0, 0), (90, 1, 0)), "md"),
    (rows((0, 0, 0), (100, 181, 0)), "inclinación"),
    (rows((0, 0, 0), (100, 1, 361)), "azimut"),
    ([SurveyRow(0, 0, 0), SurveyRow(100, 0, 0, tvd=120)], "tvd"),
])
def test_blocking_errors(data, needle):
    errors, _ = errors_and_warnings(data)
    assert any(needle in e.lower() for e in errors), errors


def test_md_must_pass_the_existing_last_station():
    errors, _ = errors_and_warnings(rows((900, 5, 10)), tie_in=SurveyRow(1000, 5, 10, tvd=990, ns=0, ew=0),
                                    existing_last_md=1000)
    assert any("1000" in e for e in errors)


def test_warnings_do_not_block():
    data = [SurveyRow(0, 0, 0, type_station="tie in point"), SurveyRow(30, 15, 0), SurveyRow(500, 15, 0, tvd=480)]
    errors, warnings = errors_and_warnings(data)
    text = " ".join(warnings).lower()
    assert errors == [] and "dls" in text and "tvd" in text and "salto" in text


def test_first_station_should_be_tie_in_for_new_trajectory():
    _, warnings = errors_and_warnings(rows((0, 0, 0), (30, 1, 0)), new_trajectory=True)
    assert any("tie in point" in w for w in warnings)


def test_flagged_stations_are_the_suspicious_doglegs():
    from features.witsml_transmission.domain.survey import flagged_stations
    data = minimum_curvature(rows((0, 19, 132), (30, 20, 132), (60, 21, 132), (90, 22, 312), (120, 23, 132)), "m")
    assert flagged_stations(data, "m") == {3, 4}


def test_vertical_section_uses_the_plan_direction():
    out = minimum_curvature(rows((0, 0, 0), (100, 30, 90)), "m", vs_azimuth=0.0)
    assert out[-1].vsec == pytest.approx(out[-1].ns, abs=1e-9)  # dirección norte: VS = N/S
    out = minimum_curvature(rows((0, 0, 0), (100, 30, 90)), "m", vs_azimuth=90.0)
    assert out[-1].vsec == pytest.approx(out[-1].ew, abs=1e-9)


def test_vertical_section_origin_offset():
    out = minimum_curvature(rows((0, 0, 0), (100, 30, 90)), "m", vs_azimuth=90.0, vs_origin=(0.0, 5.0))
    assert out[-1].vsec == pytest.approx(out[-1].ew - 5.0, abs=1e-9)


def test_dls_threshold_is_configurable():
    from features.witsml_transmission.domain.survey import flagged_stations
    data = minimum_curvature(rows((0, 0, 0), (30, 6, 0)), "m")  # 6°/30 m
    assert flagged_stations(data, "m") == set()
    assert flagged_stations(data, "m", per_30m=5.0) == {1}
    errors, warnings = survey_findings(data, "m", dls_per_30m=5.0)
    assert any("DLS" in w for w in warnings)
