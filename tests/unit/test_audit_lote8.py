"""Hallazgos 9, 10 y 11 de la auditoría del mapeo de canales."""
from features.channel_mapping.domain.mapping import ChannelMapping, MappingProfile
from features.channel_mapping.domain.routing import ChannelRoute, route_problems


def _profile(*channels):
    return MappingProfile("P", "depth", "0110", "DMEA", "m", list(channels))


# Hallazgo 9: «Llega en» sin «Se envía en» no se puede convertir y debe bloquear.
def test_source_unit_without_send_unit_is_an_error():
    p = _profile(ChannelMapping("0108", "DBTM", "", source_unit="ft"))
    assert any("DBTM" in e and "Se envía en" in e for e in p.errors())


def test_source_and_send_unit_together_still_validates_conversion():
    p = _profile(ChannelMapping("0108", "DBTM", "m", source_unit="ft"))
    assert not any("Se envía en" in e for e in p.errors())


# Hallazgo 10: el mnemónico repetido debe llevar el mnemónico, para que la fila se marque.
def test_repeated_mnemonic_error_names_the_mnemonic():
    p = _profile(ChannelMapping("0108", "ROP", "m"), ChannelMapping("0111", "rop", "m"))
    msgs = [e for e in p.errors() if "repetido" in e]
    assert msgs and msgs[0].startswith("Canal rop:")


# Hallazgo 11: dos rutas distintas para el mismo código no se descartan en silencio.
def test_two_different_routes_for_one_code_is_an_error():
    p = _profile(ChannelMapping("0108", "DBTM", "ft"))
    errors, _ = route_problems(p, [ChannelRoute("0108", "0200", "m"), ChannelRoute("0108", "0201", "m")])
    assert any("0108" in e and "varias rutas" in e for e in errors)


def test_identical_duplicate_routes_are_not_an_error():
    p = _profile(ChannelMapping("0108", "DBTM", "ft"))
    errors, _ = route_problems(p, [ChannelRoute("0108", "0200", "m"), ChannelRoute("0108", "0200", "m")])
    assert not any("varias rutas" in e for e in errors)
