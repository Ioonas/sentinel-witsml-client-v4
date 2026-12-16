import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QInputDialog  # noqa: E402

from features.transmission.presentation.transmission_panel import TransmissionPanel  # noqa: E402
from features.wits0_ingestion.domain.destinations import Destination  # noqa: E402
from features.wits0_ingestion.domain.sources import SourceConfig, TransportKind  # noqa: E402
from tests.ui.test_transmission_ctrl import RT, world  # noqa: E402,F401
from tests.ui.test_wits0_panels import app  # noqa: E402,F401


def original(c):
    c.save_source(SourceConfig("Equipo 12", TransportKind.TCP_CLIENT, host="10.0.0.5", port=5000,
                               profile_name="Depth_RN", channels=["ROPA"], destinations=[
        Destination("R", use_panel_connection=False, url=RT.url, user=RT.user, server="rt", well="W", wellbore="B",
                    log="L", log_name="Tiempo real", channels=["ROPA"], depth_offset=1.5)]))


def test_duplicate_copies_everything_but_the_log(world):
    c = world["ctrl"]
    original(c)
    copy = c.duplicate_source("Equipo 12", "Equipo 14")
    assert (copy.name, copy.host, copy.profile_name, copy.channels) == ("Equipo 14", "10.0.0.5", "Depth_RN", ["ROPA"])
    d = copy.destinations[0]
    assert (d.server, d.well, d.wellbore, d.channels, d.depth_offset) == ("rt", "W", "B", ["ROPA"], 1.5)
    assert (d.log, d.log_name) == ("", "")  # dos fuentes nunca escriben en el mismo log
    assert c.source("Equipo 12").destinations[0].log == "L"


def test_duplicate_suggests_a_free_name_and_rejects_duplicates(world):
    c = world["ctrl"]
    original(c)
    assert c.suggest_copy_name("Equipo 12") == "Equipo 12 (copia)"
    c.duplicate_source("Equipo 12", "Equipo 12 (copia)")
    assert c.suggest_copy_name("Equipo 12") == "Equipo 12 (copia 2)"
    with pytest.raises(ValueError):
        c.duplicate_source("Equipo 12", "Equipo 12")


def test_duplicate_button_selects_the_copy_and_explains_next_step(world, monkeypatch):
    c = world["ctrl"]
    original(c)
    panel = TransmissionPanel(c)
    panel.select("Equipo 12")
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("Equipo 14", True))
    panel.duplicate()
    assert panel.selected() == "Equipo 14"
    assert "log" in panel.next_step.text().lower() and panel.next_step.isVisibleTo(panel)
    assert panel.tabs.currentIndex() == 1  # va a Destinos para elegir el log
