from types import SimpleNamespace

from features.channel_mapping.domain.mapping import ChannelMapping, MappingProfile
from features.wits0_ingestion.domain.destinations import Destination, effective_channels


def _profile():
    return MappingProfile("P", "depth", "0110", "DMEA", "m", [
        ChannelMapping("0113", "ROPA", "m/h"),
        ChannelMapping("0121", "SPPA", "kPa", enabled=False),
        ChannelMapping("0142", "TQA", "N.m"),
    ])


def _dest(channels=()):
    return Destination(name="D", server="s", well="w", wellbore="b", log="l", channels=list(channels))


def test_only_keeps_exact_selection_and_enables_it():
    out = _profile().only(["SPPA"])
    assert [c.mnemonic for c in out.channels] == ["SPPA"]
    assert out.channels[0].enabled is True


def test_only_with_empty_list_has_no_channels_not_all():
    assert _profile().only([]).channels == []


def test_default_selection_is_enabled_channels():
    assert effective_channels(SimpleNamespace(channels=[]), _dest(), _profile()) == ["ROPA", "TQA"]


def test_source_explicit_list_may_include_disabled_channel():
    src = SimpleNamespace(channels=["SPPA", "ROPA"])
    assert effective_channels(src, _dest(), _profile()) == ["ROPA", "SPPA"]


def test_destination_restricts_source_selection_never_widens_it():
    src = SimpleNamespace(channels=["ROPA", "TQA"])
    assert effective_channels(src, _dest(["TQA", "SPPA"]), _profile()) == ["TQA"]


def test_destination_list_alone_defines_selection_when_source_uses_default():
    assert effective_channels(SimpleNamespace(channels=[]), _dest(["SPPA"]), _profile()) == ["SPPA"]


def test_stale_mnemonic_in_source_resolves_to_nothing():
    assert effective_channels(SimpleNamespace(channels=["BORRADO"]), _dest(), _profile()) == []


def test_destination_may_reference_disabled_channel_of_profile():
    d = _dest(["SPPA"])
    assert d.errors(profile=_profile()) == []


def test_stale_selection_blocks_sending_instead_of_sending_everything():
    chosen = effective_channels(SimpleNamespace(channels=["BORRADO"]), _dest(), _profile())
    assert _profile().only(chosen).errors()  # sin canales que enviar: el envío se bloquea
