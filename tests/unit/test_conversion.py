import pytest

from features.channel_mapping.domain.conversion import conversion, targets


def approx(pair, a, b):
    assert pair is not None
    assert pair[0] == pytest.approx(a, rel=1e-9)
    assert pair[1] == pytest.approx(b, abs=1e-9)


def test_psi_to_kpa_is_a_plain_factor():
    approx(conversion("psi", "kPa"), 6.894757, 0.0)


def test_fahrenheit_to_celsius_has_offset():
    approx(conversion("degF", "degC"), 5 / 9, -160 / 9)


def test_different_quantities_do_not_convert():
    assert conversion("psi", "m") is None
    assert conversion("psi", "no-existe") is None


def test_same_unit_is_identity():
    assert conversion("m", "m") == (1.0, 0.0)


def test_targets_share_the_quantity():
    t = targets("psi")
    assert "kPa" in t and "bar" in t and "m" not in t


# ---- conversión de valores, incluidas las recíprocas ------------------------------

from features.channel_mapping.domain.conversion import can_convert, convert, relation, sources_for  # noqa: E402


def test_convert_affine_value():
    assert convert(100, "kPa", "psi") == pytest.approx(14.503774, rel=1e-6)


def test_rop_minutes_per_metre_to_metres_per_hour():
    assert convert(2, "min/m", "m/h") == pytest.approx(30.0)
    assert convert(30, "m/h", "min/m") == pytest.approx(2.0)
    assert convert(1, "s/ft", "ft/h") == pytest.approx(3600.0)


def test_reciprocal_of_zero_is_null():
    assert convert(0, "min/m", "m/h") is None


def test_impossible_conversion_is_null():
    assert convert(5, "psi", "m") is None
    assert not can_convert("psi", "m")
    assert can_convert("min/m", "ft/h") and can_convert("kdaN", "klbf")


def test_relation_text():
    assert relation("kPa", "psi") == "1 kPa = 0.145038 psi"
    assert relation("min/m", "m/h") == "m/h = 60 ÷ min/m"
    assert relation("m", "m") == ""


def test_sources_for_includes_reciprocal_and_source_only_units():
    s = sources_for("m/h")
    assert "min/m" in s and "ft/h" in s and "m/h" in s
    assert "kdaN" in sources_for("klbf")
    assert sources_for("no-existe") == []
