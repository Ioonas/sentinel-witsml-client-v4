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
    (dict(channels=[ChannelMapping("0113", "A", "m/h"), ChannelMapping("0113", "B", "m/h")]), "código 0113"),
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
