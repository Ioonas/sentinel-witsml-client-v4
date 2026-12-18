"""Diálogo «Unidad y offset»: llega en → se envía en → offset, con vista previa."""
import pytest

pytest.importorskip("PySide6")
from features.channel_mapping.domain.mapping import ChannelMapping  # noqa: E402
from features.channel_mapping.presentation.unit_dialog import UnitDialog  # noqa: E402
from tests.ui.test_wits0_panels import app  # noqa: E402,F401


def test_shows_relation_rule_and_preview(app):
    d = UnitDialog(None, ChannelMapping("0121", "SPPA", "psi", source_unit="kPa", offset=1), live="2800")
    assert d.relation.text() == "1 kPa = 0.145038 psi"
    assert "psi" in d.offset_unit.text()
    assert d.sample.text() == "2800"
    assert d.result.text().startswith("407.1057") and d.result.text().endswith("psi")
    assert "convertir" in d.rule.text().lower()
    d.offset.setText("2")
    assert d.result.text().startswith("408.1057")
    ch = d.channel()
    assert (ch.source_unit, ch.unit, ch.offset) == ("kPa", "psi", 2.0)


def test_same_unit_means_no_conversion(app):
    d = UnitDialog(None, ChannelMapping("0113", "ROPA", "m/h"))
    d.arrives.setCurrentText("m/h")
    assert d.relation.text() == "Sin conversión."
    assert d.channel().source_unit == ""


def test_only_compatible_units_are_offered(app):
    d = UnitDialog(None, ChannelMapping("0113", "ROPA", "m/h"))
    offered = [d.arrives.itemText(i) for i in range(d.arrives.count())]
    assert "ft/h" in offered and "min/m" not in offered
    d.arrives.setCurrentText("min/m")  # escrito a mano
    assert "no se puede" in d.problem.text().lower() and not d.ok_btn.isEnabled()


def test_impossible_conversion_blocks_accept(app):
    d = UnitDialog(None, ChannelMapping("0121", "SPPA", "psi"))
    d.arrives.setCurrentText("m")
    assert "no se puede" in d.problem.text().lower()
    assert not d.ok_btn.isEnabled()
    d.offset.setText("abc")
    d.arrives.setCurrentText("kPa")
    assert not d.ok_btn.isEnabled() and "offset" in d.problem.text().lower()


def test_legacy_factor_can_be_removed(app):
    d = UnitDialog(None, ChannelMapping("0113", "ROPA", "m/h", factor=2), live="3")
    assert not d.legacy.isHidden() and "×2" in d.legacy.text()
    assert d.result.text() == "6 m/h"
    d.legacy.setChecked(True)
    assert d.result.text() == "3 m/h"
    assert d.channel().factor == 1.0


def test_null_sample_is_not_converted(app):
    d = UnitDialog(None, ChannelMapping("0121", "SPPA", "psi", source_unit="kPa", offset=1), live="-999.25")
    assert d.result.text() == "nulo: se envía vacío, sin convertir ni sumar offset"


def test_valid_range_is_edited_and_previewed(app):
    d = UnitDialog(None, ChannelMapping("0121", "SPPA", "psi", source_unit="kPa", valid_min=0, valid_max=7500),
                   live="60000")
    assert d.range_min.text() == "0" and d.range_max.text() == "7500" and "psi" in d.range_unit.text()
    assert "fuera del rango" in d.result.text()
    d.range_max.setText("")
    assert d.result.text().endswith("psi") and d.channel().valid_max is None
    d.range_min.setText("10"); d.range_max.setText("5")
    assert not d.ok_btn.isEnabled() and "rango" in d.problem.text().lower()
