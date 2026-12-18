import pytest

from features.channel_mapping.domain.mapping import ChannelMapping, MappingProfile, TimeSource
from features.channel_mapping.domain.wizard import (
    Candidate, apply, channel, from_catalog, from_live, from_template, mark_mapped, preview,
    status, suggest_index,
)
from shared.licensing import FixedGate, Module

INDEX = MappingProfile(name="Equipo 12", index_kind="depth", index_code="0110", index_mnemonic="DMEA",
                       index_unit="m")


def cand(code="0121", mnem="SPPA", src="psi", unit="psi", **kw):
    return Candidate(code=code, mnemonic=mnem, source_unit=src, unit=unit, **kw)


def test_from_live_uses_catalog_and_flags_unknown_codes():
    cands = from_live({"0998": "17", "0110": "2012"})
    assert [c.code for c in cands] == ["0110", "0998"]
    assert cands[0].mnemonic == "DMEA" and cands[0].live == "2012" and cands[0].selected
    assert cands[1].mnemonic == ""
    assert status(cands[1], cands, INDEX)[0] == "error"


def test_index_row_is_not_a_channel():
    cands = from_live({"0110": "2012", "0113": "20"})
    assert status(cands[0], cands, INDEX)[0] == "index"
    assert [c.code for c in apply(cands, INDEX, None).channels] == ["0113"]


def test_template_and_catalog_sources():
    t = from_template("Depth_RN")
    assert t and all(c.selected for c in t)
    assert suggest_index(t).code == "0110"
    cat = from_catalog()
    assert len(cat) > 100 and not any(c.selected for c in cat)


def test_conversion_keeps_the_arriving_unit_and_calibration_goes_after():
    ch = channel(cand(unit="kPa", calibration=10))
    assert (ch.source_unit, ch.unit, ch.factor, ch.offset) == ("psi", "kPa", 1.0, 10)
    assert preview(cand(unit="kPa", live="100")) == "689.4757"
    assert preview(cand(unit="kPa", live="100", calibration=10)) == "699.4757"  # offset en kPa, después
    assert preview(cand(live="abc")) == "—" and preview(cand()) == "—"
    assert channel(cand()).source_unit == ""  # misma unidad: sin conversión


def test_wizard_rejects_incompatible_units():
    c = Candidate("0113", "ROPA", "min/m", "m/h", live="2")
    assert preview(c) == "—"
    assert status(c, [c], INDEX) == ("error", "No se puede convertir min/m a m/h.")


def test_unconvertible_unit_is_an_error():
    c = cand(unit="m")
    assert status(c, [c], INDEX) == ("error", "No se puede convertir psi a m.")


def test_conversion_requires_its_module():
    c = cand(unit="kPa")
    level, why = status(c, [c], INDEX, FixedGate({Module.CORE}))
    assert level == "error" and "Conversión de unidades" in why


def test_duplicate_mnemonic_and_shared_sensor():
    a, b = cand(), cand(mnem="sppa")
    assert status(b, [a, b], INDEX)[0] == "error"
    c = cand(mnem="SPPB")
    assert status(c, [a, c], INDEX)[0] == "warn"
    assert status(c, [a, c], INDEX, FixedGate({Module.CORE}))[0] == "error"


def test_unselected_rows_do_not_count():
    a, b = cand(), cand(mnem="SPPA", selected=False)
    assert status(a, [a, b], INDEX)[0] == "ok"
    assert status(b, [a, b], INDEX)[0] == "off"


def test_merge_into_open_profile_does_not_duplicate():
    target = MappingProfile(name="Equipo 12", index_kind="depth", index_code="0110", index_mnemonic="DMEA",
                            index_unit="m", channels=[ChannelMapping("0113", "ROPA", "m/h", offset=2)])
    cands = from_live({"0110": "1", "0113": "2", "0121": "3"})
    mark_mapped(cands, target)
    assert [c.selected for c in cands] == [False, False, True]
    assert status(cands[1], cands, target)[0] == "off"
    result = apply(cands, target, target)
    assert [(c.code, c.offset) for c in result.channels] == [("0113", 2), ("0121", 0.0)]
    assert result.errors() == []


def test_time_index_from_clock_keeps_all_codes_as_channels():
    clock = MappingProfile(name="T", index_kind="time", index_code="", index_mnemonic="TIME", index_unit="",
                           time_source=TimeSource.CLOCK)
    cands = from_live({"0110": "1"})
    assert status(cands[0], cands, clock)[0] == "ok"


def test_catalog_candidate_knows_kdn_arrives_in_kdan():
    from features.channel_mapping.domain.wizard import from_live
    (hook,) = from_live({"0114": "25"})
    assert (hook.mnemonic, hook.source_unit, hook.unit) == ("HKLA", "kdaN", "kN")


def test_templates_suggest_non_negative_ranges():
    from features.channel_mapping.domain.mapping import profile_from_service
    from features.channel_mapping.domain.wizard import channel, from_template
    p = profile_from_service("Depth_RN", "0110")
    by_unit = {c.unit: c.valid_min for c in p.channels}
    assert by_unit.get("Pa") == 0.0 and by_unit.get("rpm") == 0.0
    assert by_unit.get("degC") is None and by_unit.get("m/h") is None
    cands = from_template("Depth_RN")
    pressure = next(c for c in cands if c.unit == "Pa")
    assert channel(pressure).valid_min == 0.0
