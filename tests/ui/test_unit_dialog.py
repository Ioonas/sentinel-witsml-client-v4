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


def test_reciprocal_and_zero_preview(app):
    d = UnitDialog(None, ChannelMapping("0113", "ROPA", "m/h", source_unit="min/m"), live="0")
    assert d.relation.text() == "m/h = 60 ÷ min/m"
    assert "nulo" in d.result.text().lower()
    d.sample.setText("4")
    assert d.result.text() == "15 m/h"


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
