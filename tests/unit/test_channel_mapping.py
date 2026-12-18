from datetime import datetime, timezone

import pytest

from features.channel_mapping.domain.catalog import SERVICE_PROFILES, WITS0_CATALOG
from features.channel_mapping.domain.mapping import (
    ChannelMapping,
    MappingProfile,
    RowBatcher,
    TimeSource,
    build_row,
    profile_from_service,
)
from features.witsml_transmission.domain import units

NOW = datetime(2026, 12, 14, 18, 30, 0, tzinfo=timezone.utc)


def depth_profile(**kw):
    base = dict(name="Perforación", index_kind="depth", index_code="0110", index_mnemonic="DMEA",
                index_unit="m", channels=[ChannelMapping("0113", "ROPA", "m/h"),
                                          ChannelMapping("0116", "WOBA", "Mgf", factor=0.001)])
    base.update(kw)
    return MappingProfile(**base)


def test_catalog_and_profiles_use_only_valid_units():
    bad = {u for _, u, _ in WITS0_CATALOG.values() if u and not units.is_valid(u)}
    bad |= {u for items in SERVICE_PROFILES.values() for _, _, u, _ in items if u and not units.is_valid(u)}
    assert bad == set()


def test_valid_profile_has_no_errors():
    assert depth_profile().errors() == []


@pytest.mark.parametrize("change,needle", [
    (dict(index_unit="s"), "longitud"),
    (dict(index_code="110"), "código"),
    (dict(channels=[ChannelMapping("0113", "DMEA", "m/h")]), "repetido"),
    (dict(channels=[ChannelMapping("0113", "RO PA", "m/h")]), "caracteres"),
    (dict(channels=[ChannelMapping("0110", "X", "m")]), "índice"),
    (dict(channels=[]), "al menos un canal"),
])
def test_profile_errors(change, needle):
    errors = " ".join(depth_profile(**change).errors()).lower()
    assert needle.lower() in errors, errors


def test_unit_outside_dictionary_is_a_warning():
    p = depth_profile(channels=[ChannelMapping("0113", "ROPA", "ft/hr")])
    assert p.errors() == [] and "ft/hr" in " ".join(p.warnings())


def test_build_depth_row_applies_factor_offset_and_nulls():
    p = depth_profile(channels=[ChannelMapping("0113", "ROPA", "m/h", offset=1),
                                ChannelMapping("0116", "WOBA", "Mgf", factor=0.001),
                                ChannelMapping("0121", "SPPA", "kPa")])
    row = build_row(p, {"0110": "2500.5", "0113": "10", "0116": "12000", "0121": "abc"}, NOW)
    assert row == ["2500.5", "11", "12", ""]


def test_disabled_channels_are_not_columns():
    p = depth_profile(channels=[ChannelMapping("0113", "ROPA", "m/h"),
                                ChannelMapping("0116", "WOBA", "Mgf", enabled=False)])
    assert p.mnemonics() == ["DMEA", "ROPA"]
    assert build_row(p, {"0110": "1", "0113": "2", "0116": "3"}, NOW) == ["1", "2"]


def test_row_without_index_is_dropped():
    assert build_row(depth_profile(), {"0113": "10"}, NOW) is None
    assert build_row(depth_profile(), {"0110": "n/a"}, NOW) is None


def test_time_index_from_receive_clock():
    p = MappingProfile("Tiempo", "time", "", "TIME", "", [ChannelMapping("0113", "ROPA", "m/h")],
                       time_source=TimeSource.CLOCK)
    assert p.errors() == []
    assert build_row(p, {"0113": "5"}, NOW) == ["2026-12-14T18:30:00.000Z", "5"]


def test_time_index_from_epoch_code():
    p = MappingProfile("Tiempo", "time", "0199", "TIME", "", [ChannelMapping("0113", "ROPA", "m/h")],
                       time_source=TimeSource.EPOCH_CODE)
    assert build_row(p, {"0199": "1734201000", "0113": "5"}, NOW)[0] == "2024-12-14T18:30:00.000Z"


def test_date_and_time_codes_are_utc_by_default():
    """Especificación WITS, ítems RR05/RR06: AAMMDD y HHMMSS en UTC, comunes a todos los registros."""
    p = MappingProfile("Tiempo", "time", "0106", "TIME", "", [ChannelMapping("0113", "ROPA", "m/h")],
                       time_source=TimeSource.DATE_TIME_CODES, date_code="0105")
    assert p.date_time_utc
    row = build_row(p, {"0105": "261214", "0106": "183000", "0113": "5"}, NOW, utc_offset_minutes=-360)
    assert row[0] == "2026-12-14T18:30:00.000Z"


def test_date_and_time_codes_in_local_time_option():
    p = MappingProfile("Tiempo", "time", "0106", "TIME", "", [ChannelMapping("0113", "ROPA", "m/h")],
                       time_source=TimeSource.DATE_TIME_CODES, date_code="0105", date_time_utc=False)
    row = build_row(p, {"0105": "261214", "0106": "123000", "0113": "5"}, NOW, utc_offset_minutes=-360)
    assert row[0] == "2026-12-14T18:30:00.000Z"  # 12:30 hora local (UTC-6) → 18:30 UTC


def test_date_and_time_sent_as_floats_without_leading_zeros():
    """Pason: todos los valores WITS viajan como flotantes (####.##)."""
    p = MappingProfile("Tiempo", "time", "0106", "TIME", "", [ChannelMapping("0113", "ROPA", "m/h")],
                       time_source=TimeSource.DATE_TIME_CODES, date_code="0105")
    assert build_row(p, {"0105": "10404.00", "0106": "1015.00"}, NOW)[0] == "2001-04-04T00:10:15.000Z"


def test_batcher_rejects_non_increasing_and_respects_limits():
    b = RowBatcher(time_index=False)
    for idx in ["1", "2", "2", "1.5", "3", "4", "5"]:
        b.add([idx, "0"])
    assert b.rejected == 2 and b.pending == 5
    first = b.take(max_nodes=2, max_points=100, width=2)
    assert [r[0] for r in first] == ["1", "2"]
    assert [r[0] for r in b.take(max_nodes=10, max_points=5, width=2)] == ["3", "4"]
    assert b.pending == 1


def test_batcher_requeue_after_failed_send_keeps_order():
    b = RowBatcher(time_index=False)
    for idx in ["1", "2", "3"]:
        b.add([idx, "0"])
    batch = b.take(10, 100, 2)
    b.requeue(batch)
    assert [r[0] for r in b.take(10, 100, 2)] == ["1", "2", "3"]


def test_batcher_resumes_after_server_end_index():
    b = RowBatcher(time_index=False, last_index="10")
    b.add(["9", "0"])
    b.add(["11", "0"])
    assert b.rejected == 1 and b.pending == 1


def test_profile_from_service_template():
    p = profile_from_service("Depth_RN", index_code="0110")
    assert p.index_mnemonic == "DMEA" and p.index_unit == "m" and p.index_kind == "depth"
    assert "0110" not in [c.code for c in p.channels] and p.errors() == []


def test_index_kind_comes_from_the_unit_not_the_legacy_time_list():
    cement = profile_from_service("Cementación_RN", index_code="1799")
    assert cement.index_kind == "time" and cement.index_mnemonic == "TIME"
    density = profile_from_service("Cementación_RN", index_code="1719")  # CDIA g/cm3
    assert density.index_kind == "depth" and density.errors()  # no es una unidad de longitud


def test_clock_check_detects_local_time_sent_as_utc():
    from features.channel_mapping.domain.mapping import clock_check
    p = MappingProfile("Tiempo", "time", "0106", "TIME", "", [ChannelMapping("0113", "ROPA", "m/h")],
                       time_source=TimeSource.DATE_TIME_CODES, date_code="0105")
    ok = clock_check(p, {"0105": "261214", "0106": "183010"}, NOW)
    assert ok.skew_seconds == 10 and not ok.looks_like_zone_offset
    shifted = clock_check(p, {"0105": "261214", "0106": "123000"}, NOW)  # equipo en hora local UTC-6
    assert shifted.skew_seconds == -6 * 3600 and shifted.looks_like_zone_offset
    assert clock_check(depth_profile(), {"0110": "1"}, NOW) is None  # sin índice de tiempo de la trama


# ---- llega en → se envía en → offset ------------------------------------------------

from features.channel_mapping.domain.mapping import migrate_channel  # noqa: E402
from shared.licensing import FixedGate, Module  # noqa: E402


def test_row_converts_then_adds_offset_in_the_sent_unit():
    p = depth_profile(channels=[ChannelMapping("0121", "SPPA", "psi", source_unit="kPa", offset=1)])
    row = build_row(p, {"0110": "1", "0121": "100"}, NOW)
    assert float(row[1]) == pytest.approx(100 / 6.894757 + 1, rel=1e-9)


def test_rop_minutes_per_metre_cannot_be_sent_as_metres_per_hour():
    p = depth_profile(channels=[ChannelMapping("0113", "ROPA", "m/h", source_unit="min/m")])
    assert "no se puede convertir" in " ".join(p.errors()).lower()
    assert build_row(p, {"0110": "1", "0113": "2"}, NOW) == ["1", ""]


def test_impossible_conversion_is_an_error_and_never_sends_raw():
    p = depth_profile(channels=[ChannelMapping("0121", "SPPA", "psi", source_unit="m")])
    assert "no se puede convertir" in " ".join(p.errors()).lower()
    assert build_row(p, {"0110": "1", "0121": "7"}, NOW) == ["1", ""]


def test_conversion_needs_the_license_module():
    p = depth_profile(channels=[ChannelMapping("0121", "SPPA", "psi", source_unit="kPa")])
    assert p.errors(FixedGate({Module.CORE}))
    assert p.errors() == []


def _sent(c, raw):
    p = depth_profile(channels=[c])
    return float(build_row(p, {"0110": "1", c.code: str(raw)}, NOW)[1])


@pytest.mark.parametrize("old", [
    ChannelMapping("0121", "SPPA", "kPa", factor=6.894757, offset=5),  # el que escribía el asistente
    ChannelMapping("0124", "TMPI", "degC", factor=5 / 9, offset=-160 / 9 + 2),
    ChannelMapping("0108", "DBTM", "m", factor=0.3048),
])
def test_migration_finds_the_source_unit_and_sends_the_same(old):
    new = migrate_channel(old)
    assert new.factor == 1.0 and new.source_unit
    for raw in (0, 12.5, 3000):
        assert _sent(new, raw) == pytest.approx(_sent(old, raw), rel=1e-9, abs=1e-9)


def test_migration_keeps_an_unmatched_factor_and_warns():
    old = ChannelMapping("0113", "ROPA", "m/h", factor=2, offset=1)
    new = migrate_channel(old)
    assert (new.factor, new.offset, new.source_unit) == (2, 1, "")
    assert "factor heredado" in " ".join(depth_profile(channels=[new]).warnings()).lower()


def test_migration_leaves_plain_channels_alone():
    c = ChannelMapping("0113", "ROPA", "m/h", offset=3)
    assert migrate_channel(c) == c


def test_migration_needs_an_exact_match_so_nothing_sent_changes():
    old = ChannelMapping("0121", "SPPA", "kPa", factor=6.8948)
    assert migrate_channel(old) == old


def test_arriving_in_the_sent_unit_is_stored_as_no_conversion():
    assert ChannelMapping("0113", "ROPA", "m/h", source_unit="m/h") == ChannelMapping("0113", "ROPA", "m/h")



# ---- nulos WITS ----------------------------------------------------------------------

from features.channel_mapping.domain.mapping import WITS_NULL, wits_value  # noqa: E402


@pytest.mark.parametrize("text", ["-999.25", "-999.250", " -999.25 ", "", "nan", "NaN", "inf", "-inf", "abc", None])
def test_wits_nulls_and_garbage_are_not_values(text):
    assert wits_value(text) is None


def test_wits_value_parses_numbers():
    assert wits_value("12.5") == 12.5 and wits_value("-999.24") == -999.24 and WITS_NULL == -999.25


def test_nulls_are_never_converted_nor_offset_and_go_as_empty_cells():
    p = depth_profile(channels=[ChannelMapping("0121", "SPPA", "Pa", source_unit="kPa"),
                                ChannelMapping("0126", "TVA", "m3", offset=2.5),
                                ChannelMapping("0124", "SPM2", "1/min")])
    row = build_row(p, {"0110": "1", "0121": "-999.25", "0126": "-999.25", "0124": "-999.25"}, NOW)
    assert row == ["1", "", "", ""]


def test_null_index_means_no_row():
    assert build_row(depth_profile(), {"0110": "-999.25", "0113": "5"}, NOW) is None


def test_time_profile_named_like_a_depth_curve_is_warned():
    p = MappingProfile("T", "time", "", "DMEA", "", [ChannelMapping("0113", "ROPA", "m/h")])
    assert any("tiempo" in w.lower() and "DMEA" in w for w in p.warnings())


# ---- rango válido -------------------------------------------------------------------

def test_values_outside_the_valid_range_are_sent_as_null_and_reported():
    p = depth_profile(channels=[ChannelMapping("0121", "SPPA", "psi", source_unit="kPa", valid_min=0, valid_max=7500),
                                ChannelMapping("0113", "ROPA", "m/h")])
    out = []
    assert build_row(p, {"0110": "1", "0121": "2", "0113": "4"}, NOW, out_of_range=out)[1] != ""
    row = build_row(p, {"0110": "2", "0121": "-50", "0113": "4"}, NOW, out_of_range=out)
    assert row[1] == "" and row[2] == "4" and out == ["SPPA"]


def test_valid_range_must_be_ordered():
    p = depth_profile(channels=[ChannelMapping("0113", "ROPA", "m/h", valid_min=10, valid_max=5)])
    assert any("rango" in e.lower() for e in p.errors())
