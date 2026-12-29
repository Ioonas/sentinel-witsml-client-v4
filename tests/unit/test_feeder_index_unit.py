"""Hallazgo 7 de la auditoría: un log existente con otra unidad de índice se rechaza antes de enviar."""
import pytest

from features.channel_mapping.application.feeder import FeederTarget, LogFeeder
from features.channel_mapping.domain.mapping import ChannelMapping, MappingProfile
from features.witsml_transmission.domain.capabilities import DataObjectCap
from features.witsml_transmission.domain.models import ObjectType
from tests.unit.fakes import FakeWmls


def _profile(index_unit):
    return MappingProfile("P", "depth", "0110", "DMEA", index_unit, [ChannelMapping("0113", "ROPA", "m/h")])


def test_existing_log_with_other_index_unit_is_rejected():
    port = FakeWmls()
    port.objects[ObjectType.WELL]["W"] = ("", "")
    port.objects[ObjectType.WELLBORE]["B"] = ("W", "")
    target = FeederTarget("W", "B", "L", "log de prueba")
    LogFeeder(port, _profile("m"), target, DataObjectCap()).prepare()  # el log queda con índice en metros
    with pytest.raises(ValueError, match="DMEA"):
        LogFeeder(port, _profile("ft"), target, DataObjectCap()).prepare()


def test_existing_log_with_same_index_unit_is_accepted():
    port = FakeWmls()
    port.objects[ObjectType.WELL]["W"] = ("", "")
    port.objects[ObjectType.WELLBORE]["B"] = ("W", "")
    target = FeederTarget("W", "B", "L", "log de prueba")
    LogFeeder(port, _profile("m"), target, DataObjectCap()).prepare()
    assert LogFeeder(port, _profile("m"), target, DataObjectCap()).prepare() == "existing"
