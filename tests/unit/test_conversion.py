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
