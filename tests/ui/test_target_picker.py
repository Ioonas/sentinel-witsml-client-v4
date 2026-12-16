import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QInputDialog  # noqa: E402

from features.transmission.domain.uids import uid_from_name  # noqa: E402
from features.transmission.presentation.target_picker import TargetPicker  # noqa: E402
from features.witsml_transmission.domain.models import ObjectType  # noqa: E402
from tests.ui.test_transmission_ctrl import world  # noqa: E402,F401
from tests.ui.test_wits0_panels import app, spin  # noqa: E402,F401


def settle(w, cond):
    for _ in range(60):
        spin(w["app"], w["ctrl"], w["wmls"], 2)
        if cond():
            return
    raise AssertionError("no llegó la respuesta")


def test_uid_from_name():
    assert uid_from_name("Tiempo real · Equipo 12", set()) == "Tiempo-real-Equipo-12"
    assert uid_from_name("Perforación", {"Perforacion"}) == "Perforacion-2"
    assert len(uid_from_name("x" * 200, set())) <= 64 and uid_from_name("", set()) == "log"


def test_drill_down_wells_wellbores_logs(world):
    w = world
    w["port"].objects[ObjectType.LOG]["L1"] = ("W", "B")
    w["port"].names["L1"] = "Tiempo real"
    p = TargetPicker(None, w["ctrl"], "rt")
    settle(w, lambda: p.wells.count() == 2)
    assert [p.wells.item(i).text() for i in range(2)] == ["Pozo dos  ·  W2", "Pozo uno  ·  W"]  # por nombre
    p.wells.setCurrentRow(1)
    settle(w, lambda: p.wellbores.count() == 1)
    p.wellbores.setCurrentRow(0)
    settle(w, lambda: p.logs.count() == 2)  # «Log nuevo…» + L1
    p.logs.setCurrentRow(1)
    assert p.selection() == ("W", "B", "L1", "Tiempo real", "Pozo uno", "Agujero")
    assert p.ok_btn.isEnabled()


def test_new_log_gets_uid_from_its_name(world):
    w = world
    p = TargetPicker(None, w["ctrl"], "rt")
    settle(w, lambda: p.wells.count() == 2)
    p.wells.setCurrentRow(1)
    settle(w, lambda: p.wellbores.count() == 1)
    p.wellbores.setCurrentRow(0)
    settle(w, lambda: p.logs.count() >= 1)
    p.logs.setCurrentRow(0)
    p.new_log_name.setText("Tiempo real 2")
    assert p.selection()[2:4] == ("Tiempo-real-2", "Tiempo real 2")


def test_new_well_is_created_and_selected(world, monkeypatch):
    w = world
    answers = iter([("Pozo nuevo", True)])
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: next(answers))
    p = TargetPicker(None, w["ctrl"], "rt")
    settle(w, lambda: p.wells.count() == 2)
    p.new_well()
    settle(w, lambda: p.wells.count() == 3 and p.wells.currentItem() is not None)
    assert p.wells.currentItem().text().startswith("Pozo nuevo")
    assert "Pozo-nuevo" in w["port"].objects[ObjectType.WELL]


def test_server_error_is_shown(world):
    w = world
    p = TargetPicker(None, w["ctrl"], "")  # panel sin conectar
    settle(w, lambda: bool(p.error_label.text()))
    assert "panel" in p.error_label.text().lower() and not p.ok_btn.isEnabled()


def test_current_location_is_preselected(world):
    w = world
    w["port"].objects[ObjectType.LOG]["L1"] = ("W", "B")
    p = TargetPicker(None, w["ctrl"], "rt", current=("W", "B", "L1"))
    settle(w, lambda: p.logs.currentItem() is not None and p.logs.count() == 2)
    assert p.selection()[:3] == ("W", "B", "L1")


def test_new_log_is_created_on_the_server_when_accepted(world):
    w = world
    p = TargetPicker(None, w["ctrl"], "rt", profile_name="Depth_RN")
    settle(w, lambda: p.wells.count() == 2)
    p.wells.setCurrentRow(1)
    settle(w, lambda: p.wellbores.count() == 1)
    p.wellbores.setCurrentRow(0)
    settle(w, lambda: p.logs.count() >= 1)
    p.logs.setCurrentRow(0)
    p.new_log_name.setText("Tiempo real")
    assert p.ok_btn.text() == "Crear log y usarlo"
    p.accept()
    settle(w, lambda: p.result() == 1)
    w["app"].processEvents()
    assert p.selection()[2:4] == ("Tiempo-real", "Tiempo real")  # justo al cerrar, sin esperar recargas
    assert w["port"].objects[ObjectType.LOG]["Tiempo-real"] == ("W", "B")
    assert p.selection()[2:4] == ("Tiempo-real", "Tiempo real")


def test_create_log_uses_every_curve_of_the_profile(world):
    w = world
    sent_xml, original = [], w["port"].add_to_store
    w["port"].add_to_store = lambda t, x, o="": (sent_xml.append(x), original(t, x, o))[1]
    got = []
    w["ctrl"].create_log("rt", "W", "B", "LX", "Log X", "Depth_RN", got.append)
    settle(w, lambda: got)
    assert got == [True]
    profile = w["ctrl"].profile("Depth_RN")
    sent = sent_xml[-1]
    assert all(f"<mnemonic>{c.mnemonic}</mnemonic>" in sent for c in profile.active())
    assert f"<mnemonic>{profile.index_mnemonic}</mnemonic>" in sent
