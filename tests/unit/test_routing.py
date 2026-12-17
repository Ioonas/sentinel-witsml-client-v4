from datetime import datetime, timezone

from features.channel_mapping.domain.mapping import ChannelMapping, MappingProfile, build_row
from features.channel_mapping.domain.routing import (
    ChannelRoute, clean_routes, live_candidates, route_problems, routed,
)
from shared.licensing import FixedGate, Module

NOW = datetime(2026, 12, 17, tzinfo=timezone.utc)


def _profile():
    return MappingProfile("Depth_RN", "depth", "0110", "DMEA", "m", [
        ChannelMapping("0113", "ROPA", "m/h"),
        ChannelMapping("0116", "WOBA", "klbf", factor=2.0),
        ChannelMapping("0121", "SPPA", "kPa"),
    ])


def test_routed_reads_channel_and_index_from_physical_codes():
    p = routed(_profile(), [ChannelRoute("0113", "0141"), ChannelRoute("0110", "0108")])
    assert [c.code for c in p.channels] == ["0141", "0116", "0121"] and p.index_code == "0108"
    row = build_row(p, {"0108": "2450.5", "0141": "21.3", "0113": "999", "0116": "4", "0121": "1"}, NOW)
    assert row == ["2450.5", "21.3", "8", "1"]
    assert _profile().channels[0].code == "0113"  # el perfil original no cambia


def test_from_unit_replaces_the_arriving_unit_and_keeps_the_offset():
    p = routed(_profile(), [ChannelRoute("0116", "0142", "klbf")])
    assert (p.channels[1].factor, p.channels[1].source_unit) == (1.0, "")  # llega en klbf: sin conversión ni ×2
    prof = _profile()
    prof.channels[2].offset = 5.0
    p = routed(prof, [ChannelRoute("0121", "0142", "psi")])
    assert (p.channels[2].source_unit, p.channels[2].offset) == ("psi", 5.0)
    row = build_row(p, {"0110": "1", "0142": "10"}, NOW)
    assert float(row[3]) == 10 * 6.894757 + 5


def test_route_from_unit_can_be_reciprocal():
    p = routed(_profile(), [ChannelRoute("0113", "0150", "min/m")])
    assert build_row(p, {"0110": "1", "0150": "4"}, NOW)[1] == "15"
    errors, _ = route_problems(_profile(), [ChannelRoute("0113", "0150", "min/m")])
    assert errors == []


def test_routes_to_codes_not_in_the_profile_are_ignored():
    p = routed(_profile(), [ChannelRoute("0999", "0141")])
    assert [c.code for c in p.channels] == ["0113", "0116", "0121"]


def test_clean_routes_drops_self_routes_and_keeps_the_last_per_code():
    got = clean_routes([ChannelRoute("0113", "0113"), ChannelRoute("0116", "0141"), ChannelRoute("0116", "0142")])
    assert got == [ChannelRoute("0116", "0142")]


def test_errors():
    errors, _ = route_problems(_profile(), [ChannelRoute("0113", "141")])
    assert any("4 dígitos" in e for e in errors)
    errors, _ = route_problems(_profile(), [ChannelRoute("0113", "0141", "kPa")])
    assert any("unidad" in e.lower() and "m/h" in e for e in errors)
    errors, _ = route_problems(_profile(), [ChannelRoute("0110", "0108", "ft")])
    assert any("índice" in e for e in errors)
    errors, _ = route_problems(_profile(), [ChannelRoute("0999", "0141")])
    assert any("0999" in e and "perfil" in e for e in errors)


def test_license_blocks_new_routes_but_keeps_existing_ones():
    gate = FixedGate([])
    old = [ChannelRoute("0113", "0141")]
    errors, _ = route_problems(_profile(), [ChannelRoute("0116", "0142")], previous=old, gate=gate)
    assert any("licencia" in e.lower() for e in errors)
    assert route_problems(_profile(), old, previous=old, gate=gate)[0] == []   # conservar
    assert route_problems(_profile(), [], previous=old, gate=gate)[0] == []    # quitar
    assert routed(_profile(), old).channels[0].code == "0141"                  # transmitir sigue igual


def test_warnings():
    frame = {"0110": "1", "0141": "2", "0113": "3", "0116": "4", "0121": "5"}
    _, w = route_problems(_profile(), [ChannelRoute("0113", "0141"), ChannelRoute("0121", "0141")], frame=frame)
    assert any("0141" in x and "ROPA" in x and "SPPA" in x for x in w)
    _, w = route_problems(_profile(), [ChannelRoute("0113", "0116")], frame=frame)
    assert any("0116" in x and "WOBA" in x for x in w)
    _, w = route_problems(_profile(), [ChannelRoute("0113", "0150")], frame=frame)
    assert any("0150" in x and "trama" in x for x in w)
    assert route_problems(_profile(), [ChannelRoute("0113", "0141")], frame=frame) == ([], [])


def test_live_candidates_are_codes_the_profile_does_not_read():
    frame = {"0110": "1", "0113": "2", "0141": "21.3", "0142": "7", "0116": "4", "0121": "5"}
    assert live_candidates(_profile(), [ChannelRoute("0113", "0142")], frame) == [("0113", "2"), ("0141", "21.3")]
