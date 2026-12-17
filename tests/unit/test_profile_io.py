import pytest

from features.channel_mapping.domain.mapping import ChannelMapping, MappingProfile, TimeSource
from features.channel_mapping.domain.profile_io import (
    FORMAT, ImportResult, ProfileFormatError, export_profiles, import_v4, legacy_profile, legacy_unit, plan_import,
)
from features.wits0_ingestion.domain.sources import SourceConfig, TransportKind

P = MappingProfile("Perforación", "depth", "0110", "DMEA", "m",
                   [ChannelMapping("0113", "ROPA", "m/h", offset=1.5, description="ROP", source_unit="ft/h")])


def test_v4_round_trip():
    data = export_profiles([P])
    assert data["format"] == FORMAT and data["version"] == 1
    assert import_v4(data).profiles == [P]


def test_v4_rejects_other_files():
    with pytest.raises(ProfileFormatError):
        import_v4({"format": "otra-app", "profiles": []})
    with pytest.raises(ProfileFormatError):
        import_v4({"format": FORMAT, "version": 99, "profiles": []})


def test_legacy_units():
    assert legacy_unit("unitless") == ("Euc", True)
    assert legacy_unit("psi") == ("psi", False)
    assert legacy_unit("FT/HR") == ("ft/h", True)
    assert legacy_unit("deg") == ("dega", True)
    assert legacy_unit("xyz") == ("xyz", False)


def test_legacy_profile_conversion():
    rows = [
        {"channel": "0110", "mnemonic": "DMEA", "uom": "m", "index_role": "depth"},
        {"channel": "0113", "source_channel": "0150", "mnemonic": "ROPA", "uom": "ft/hr", "offset": 2.0,
         "description": "ROP"},
        {"channel": "0130", "mnemonic": "MFIA", "uom": "unitless"},
    ]
    profile, notes = legacy_profile("Equipo 12 · General", rows)
    assert (profile.index_kind, profile.index_code, profile.index_mnemonic, profile.index_unit) == \
        ("depth", "0110", "DMEA", "m")
    rop = profile.channels[0]
    assert (rop.code, rop.mnemonic, rop.unit, rop.offset, rop.description) == ("0150", "ROPA", "ft/h", 2.0, "ROP")
    assert profile.channels[1].unit == "Euc"
    assert any("0150" in n and "0113" in n for n in notes)
    assert profile.errors() == []


def test_legacy_time_index_reads_epoch_code():
    profile, notes = legacy_profile("T", [{"channel": "0199", "mnemonic": "TIME", "uom": "s", "index_role": "time"},
                                          {"channel": "0113", "mnemonic": "ROPA", "uom": "m/h"}])
    assert profile.is_time and profile.time_source == TimeSource.EPOCH_CODE and profile.index_code == "0199"
    assert any("hora" in n.lower() for n in notes)


def test_legacy_without_index_proposes_dmea():
    profile, notes = legacy_profile("X", [{"channel": "0110", "mnemonic": "DEPTH", "uom": "m"},
                                          {"channel": "0113", "mnemonic": "ROPA", "uom": "m/h"}])
    assert profile.index_code == "0110" and [c.code for c in profile.channels] == ["0113"]
    assert any("índice" in n for n in notes)


def test_plan_renames_conflicts_and_lists_problems():
    bad = MappingProfile("Perforación", "depth", "0110", "DMEA", "m", [])
    result = ImportResult([P, bad], [SourceConfig("Equipo", TransportKind.UDP)], ["nota"])
    plan = plan_import(result, existing_profiles=["Perforación", "Perforación (importado)"],
                       existing_sources=["Equipo"])
    assert [i.name for i in plan.profiles] == ["Perforación (importado 2)", "Perforación (importado 3)"]
    assert plan.profiles[0].problems == [] and plan.profiles[1].problems
    assert plan.sources[0].name == "Equipo (importado)" and plan.notes == ["nota"]
    assert plan.profiles[0].profile.name == "Perforación (importado 2)"


def test_v4_import_migrates_old_factors():
    old = MappingProfile("X", "depth", "0110", "DMEA", "m", [ChannelMapping("0113", "ROPA", "m/h", factor=0.3048)])
    c = import_v4(export_profiles([old])).profiles[0].channels[0]
    assert (c.source_unit, c.factor, c.offset) == ("ft/h", 1.0, 0.0)


def test_legacy_profile_converts_from_the_old_native_unit_with_offset_in_the_sent_unit():
    rows = [{"channel": "0110", "mnemonic": "DMEA", "uom": "m", "index_role": "depth"},
            {"channel": "0121", "mnemonic": "SPPA", "uom": "psi", "offset": 10.0}]
    profile, notes = legacy_profile("Equipo", rows)
    c = profile.channels[0]
    # El viejo enviaba convertir(v + 10 kPa); ahora es convertir(v) + 10 kPa expresados en psi.
    assert (c.source_unit, c.unit) == ("kPa", "psi")
    assert c.offset == pytest.approx(10 / 6.894757, rel=1e-9)
    assert any("kPa" in n and "psi" in n for n in notes)


def test_legacy_conversion_between_different_quantities_is_not_kept():
    from features.channel_mapping.domain import profile_io
    rows = [{"channel": "0110", "mnemonic": "DMEA", "uom": "m", "index_role": "depth"},
            {"channel": "0121", "mnemonic": "SPPA", "uom": "psi"}]
    original = profile_io.legacy_native_unit
    profile_io.legacy_native_unit = lambda code: "%" if code == "0121" else original(code)
    try:
        profile, notes = legacy_profile("E", rows)
    finally:
        profile_io.legacy_native_unit = original
    assert profile.channels[0].source_unit == ""
    rows[1]["uom"] = "ppm"
    profile_io.legacy_native_unit = lambda code: "%" if code == "0121" else original(code)
    try:
        profile, notes = legacy_profile("E", rows)
    finally:
        profile_io.legacy_native_unit = original
    assert profile.channels[0].source_unit == "" and any("misma magnitud" in n for n in notes)
