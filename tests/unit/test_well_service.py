import pytest

from features.witsml_transmission.application.errors import (
    HasDependentsError,
    ParentMissingError,
    WmlsError,
)
from features.witsml_transmission.application.well_service import WellService
from features.witsml_transmission.domain.models import ObjectType, WmlsResult
from tests.unit.fakes import FakeWmls


def test_save_well_creates_when_missing():
    port = FakeWmls()
    svc = WellService(port)
    assert svc.save_well("SWC-TEST-W1", "Pozo 1") == "created"
    assert "SWC-TEST-W1" in port.objects[ObjectType.WELL]


def test_save_well_updates_when_present_and_never_calls_update_for_missing():
    port = FakeWmls()
    svc = WellService(port)
    svc.save_well("SWC-TEST-W1", "Pozo 1")
    assert svc.save_well("SWC-TEST-W1", "Pozo 1 renombrado") == "updated"
    assert ("update", ObjectType.WELL, "") in port.calls
    # Un pozo nuevo nunca debe llegar a UpdateInStore (el DataStore lo rechaza).
    port.calls.clear()
    svc.save_well("SWC-TEST-W2", "Pozo 2")
    assert ("update", ObjectType.WELL, "") not in port.calls


def test_save_wellbore_requires_parent():
    svc = WellService(FakeWmls())
    with pytest.raises(ParentMissingError):
        svc.save_wellbore("SWC-TEST-W9", "SWC-TEST-B1", "Wellbore")


def test_save_wellbore_creates_then_updates():
    port = FakeWmls()
    svc = WellService(port)
    svc.save_well("SWC-TEST-W1", "Pozo 1")
    assert svc.save_wellbore("SWC-TEST-W1", "SWC-TEST-B1", "Wellbore") == "created"
    assert svc.save_wellbore("SWC-TEST-W1", "SWC-TEST-B1", "Wellbore 1") == "updated"


def test_delete_well_refuses_when_wellbores_remain():
    port = FakeWmls()
    svc = WellService(port)
    svc.save_well("SWC-TEST-W1", "Pozo 1")
    port.objects[ObjectType.WELLBORE]["SWC-TEST-B1"] = ("SWC-TEST-W1", "")
    with pytest.raises(HasDependentsError):
        svc.delete_well("SWC-TEST-W1")
    assert "SWC-TEST-W1" in port.objects[ObjectType.WELL]


def test_delete_wellbore_refuses_when_logs_remain_then_bottom_up_succeeds():
    port = FakeWmls()
    svc = WellService(port)
    svc.save_well("SWC-TEST-W1", "Pozo 1")
    svc.save_wellbore("SWC-TEST-W1", "SWC-TEST-B1", "Wellbore")
    port.objects[ObjectType.LOG]["SWC-TEST-L1"] = ("SWC-TEST-W1", "SWC-TEST-B1")
    # Con un log hijo, el borrado del wellbore debe rechazarse.
    with pytest.raises(HasDependentsError):
        svc.delete_wellbore("SWC-TEST-W1", "SWC-TEST-B1")
    del port.objects[ObjectType.LOG]["SWC-TEST-L1"]
    svc.delete_wellbore("SWC-TEST-W1", "SWC-TEST-B1")
    svc.delete_well("SWC-TEST-W1")
    assert port.objects[ObjectType.WELL] == {}
    assert port.objects[ObjectType.WELLBORE] == {}


def test_negative_result_raises_wmls_error():
    port = FakeWmls()
    svc = WellService(port)
    port.fail_next["add"] = WmlsResult(-409, "requiere indexCurve")
    with pytest.raises(WmlsError) as exc:
        svc.save_well("SWC-TEST-W1", "Pozo 1")
    assert exc.value.code == -409


def test_log_of_other_wellbore_does_not_block_delete():
    port = FakeWmls()
    svc = WellService(port)
    svc.save_well("SWC-TEST-W1", "Pozo 1")
    svc.save_wellbore("SWC-TEST-W1", "SWC-TEST-B1", "Wellbore")
    port.objects[ObjectType.LOG]["SWC-TEST-L9"] = ("SWC-TEST-W1", "SWC-TEST-B2")
    svc.delete_wellbore("SWC-TEST-W1", "SWC-TEST-B1")
    assert "SWC-TEST-B1" not in port.objects[ObjectType.WELLBORE]
