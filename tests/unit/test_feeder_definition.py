from features.channel_mapping.application.feeder import FeederTarget, LogFeeder
from features.channel_mapping.domain.mapping import ChannelMapping, MappingProfile
from features.witsml_transmission.domain.capabilities import DataObjectCap
from features.witsml_transmission.domain.models import ObjectType
from tests.unit.fakes import FakeWmls


def _definition():
    return MappingProfile("P", "depth", "0110", "DMEA", "m", [
        ChannelMapping("0113", "ROPA", "m/h"),
        ChannelMapping("0121", "SPPA", "kPa", enabled=False),
        ChannelMapping("0142", "TQA", "N.m"),
    ])


def test_prepare_creates_log_with_every_curve_of_the_definition():
    port = FakeWmls()
    port.objects[ObjectType.WELL]["W"] = ("", "")
    port.objects[ObjectType.WELLBORE]["B"] = ("W", "")
    definition = _definition()
    selected = definition.only(["ROPA"])
    target = FeederTarget("W", "B", "L", "log de prueba")
    feeder = LogFeeder(port, selected, target, _cap(), definition=definition)
    assert feeder.prepare() == "created"
    xml = port.log_xml["L"]
    for mnemonic in ("DMEA", "ROPA", "SPPA", "TQA"):
        assert f"<mnemonic>{mnemonic}</mnemonic>" in xml


def _cap():
    return DataObjectCap()
