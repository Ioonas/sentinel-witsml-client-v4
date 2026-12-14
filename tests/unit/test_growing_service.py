import pytest

from features.witsml_transmission.application.errors import ParentMissingError
from features.witsml_transmission.application.growing_service import AlreadyExistsError, GrowingService
from features.witsml_transmission.domain.models import ObjectType
from features.witsml_transmission.domain.objects import Curve
from features.witsml_transmission.presentation.forms import LogForm, StationRow, TrajectoryForm
from tests.unit.fakes import FakeWmls


@pytest.fixture
def port():
    p = FakeWmls()
    p.objects[ObjectType.WELL]["W"] = ("", "")
    p.objects[ObjectType.WELLBORE]["B"] = ("W", "")
    return p


LOG = LogForm("L1", "Log", [Curve("MD", "m"), Curve("ROP", "m/h")], [["1", "2"]])


def test_create_requires_existing_wellbore(port):
    with pytest.raises(ParentMissingError):
        GrowingService(port).create(ObjectType.LOG, "W", "NOPE", LOG.to_xml("W", "NOPE"), "L1")


def test_create_refuses_existing_object(port):
    svc = GrowingService(port)
    svc.create(ObjectType.LOG, "W", "B", LOG.to_xml("W", "B"), "L1")
    with pytest.raises(AlreadyExistsError):
        svc.create(ObjectType.LOG, "W", "B", LOG.to_xml("W", "B"), "L1")


def test_rename_uses_update_in_store_only_when_object_exists(port):
    svc = GrowingService(port)
    with pytest.raises(ValueError):
        svc.rename(ObjectType.TRAJECTORY, "W", "B", "T1", "nuevo")
    form = TrajectoryForm("T1", "Tray", [StationRow("S1", "100")])
    svc.create(ObjectType.TRAJECTORY, "W", "B", form.to_xml("W", "B"), "T1")
    svc.rename(ObjectType.TRAJECTORY, "W", "B", "T1", "nuevo")
    assert ("update", ObjectType.TRAJECTORY, "") in port.calls
    assert port.names["T1"] == "nuevo"


def test_append_requires_existing_object(port):
    with pytest.raises(ValueError):
        GrowingService(port).append(ObjectType.LOG, "W", "B", "L9", "<logs/>")
