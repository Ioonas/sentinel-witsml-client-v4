from features.channel_mapping.domain.mapping import ChannelMapping, MappingProfile
from shared.licensing import MODULE_LABELS, AllowAllGate, FixedGate, LicenseDenied, Module


def shared_sensor(**kw):
    return MappingProfile(name="P", index_kind="depth", index_code="0110", index_mnemonic="DMEA",
                          index_unit="m", channels=[ChannelMapping("0113", "ROPA", "m/h"),
                                                    ChannelMapping("0113", "ROPF", "ft/h")], **kw)


def test_module_ids_match_the_ecosystem():
    assert {m.value for m in Module} == {"core", "serial", "multi_server", "trajectory", "reporting",
                                         "uom_conversion", "advanced_routing"}
    assert all(m in MODULE_LABELS for m in Module)


def test_default_gate_allows_everything():
    assert all(AllowAllGate().allows(m) for m in Module)


def test_fixed_gate_allows_only_its_modules():
    gate = FixedGate({Module.CORE})
    assert gate.allows(Module.CORE) and not gate.allows(Module.SERIAL)


def test_license_denied_names_the_module():
    assert "Re-enrutamiento" in str(LicenseDenied(Module.ADVANCED_ROUTING))


def test_shared_sensor_is_a_warning_when_routing_is_licensed():
    p = shared_sensor()
    assert p.errors() == []
    assert any("0113 alimenta varias curvas" in w for w in p.warnings())


def test_shared_sensor_is_an_error_without_routing():
    gate = FixedGate({Module.CORE})
    p = shared_sensor()
    assert any("0113" in e for e in p.errors(gate))
    assert not any("varias curvas" in w for w in p.warnings(gate))


def test_index_code_reused_by_a_channel_stays_an_error():
    p = MappingProfile(name="P", index_kind="depth", index_code="0110", index_mnemonic="DMEA",
                       index_unit="m", channels=[ChannelMapping("0110", "X", "m")])
    assert any("índice" in e for e in p.errors())
