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


def test_only_compatible_units_convert_like_the_old_client():
    # El cliente anterior solo convertía entre unidades de la misma base SI; no había recíprocas.
    assert not can_convert("min/m", "m/h") and convert(2, "min/m", "m/h") is None
    assert not can_convert("s/ft", "ft/h")


def test_same_base_but_different_quantity_is_not_compatible():
    # Comparten base SI en el diccionario, pero miden cosas distintas.
    assert not can_convert("N.m", "Btu")       # momento de fuerza ≠ energía
    assert not can_convert("%", "ppm")         # adimensional ≠ concentración volumétrica
    assert not can_convert("degC", "ddegC")    # temperatura ≠ diferencia de temperatura
    assert can_convert("rpm", "c/s")           # velocidad angular: mismas magnitudes con otro nombre
    assert can_convert("psi", "kPa") and can_convert("kdaN", "klbf") and can_convert("galUS/min", "L/min")


def test_impossible_conversion_is_null():
    assert convert(5, "psi", "m") is None
    assert not can_convert("psi", "m")
    assert can_convert("ft/h", "m/h") and can_convert("kdaN", "klbf")


def test_relation_text():
    assert relation("kPa", "psi") == "1 kPa = 0.145038 psi"
    assert relation("min/m", "m/h") == ""
    assert relation("m", "m") == ""
    assert relation("Pa", "psi") == "1 psi = 6894.76 Pa"   # se lee mejor que 1 Pa = 0.000145038 psi


def test_sources_for_lists_only_compatible_units():
    s = sources_for("m/h")
    assert "min/m" not in s and "ft/h" in s and "m/h" in s
    assert "ppm" not in sources_for("%") and "Btu" not in sources_for("N.m")
    assert "kdaN" in sources_for("klbf")
    assert sources_for("no-existe") == []
