"""Los selectores de toda la interfaz reflejan datos nuevos sin reabrir la sección."""
import pytest

pytest.importorskip("PySide6")
from features.channel_mapping.presentation.mapping_panel import MappingPanel  # noqa: E402
from features.transmission.presentation.transmission_panel import TransmissionPanel  # noqa: E402
from features.wits0_ingestion.domain.sources import SourceConfig, TransportKind  # noqa: E402
from features.wits0_ingestion.presentation.sources_panel import SourcesPanel  # noqa: E402
from features.witsml_transmission.domain.models import ObjectType  # noqa: E402
from features.witsml_transmission.presentation.witsml_panel import WitsmlPanel  # noqa: E402
from tests.ui.test_target_picker import settle  # noqa: E402
from tests.ui.test_transmission_ctrl import world  # noqa: E402,F401
from tests.ui.test_wits0_panels import app, spin  # noqa: E402,F401


def test_new_profile_appears_in_transmission_and_mapping_lists(world):
    c = world["ctrl"]
    c.save_source(SourceConfig("Equipo", TransportKind.UDP, profile_name="Depth_RN"))
    tx, mapping = TransmissionPanel(c), MappingPanel(c)
    tx.select("Equipo")
    other = MappingPanel(c)
    other.create_from_service("Time_RN", "0110")
    c.save_profile_by_name("Time_RN")
    assert tx.cards["mapeo"].combo.findData("Time_RN") >= 0
    assert "Time_RN" in [mapping.profiles.item(i).text() for i in range(mapping.profiles.count())]


def test_new_source_and_profile_rename_refresh_sources_lists(world):
    c = world["ctrl"]
    sources, tx = SourcesPanel(c), TransmissionPanel(c)
    c.save_source(SourceConfig("Nueva", TransportKind.UDP, port=1500))
    assert any("Nueva" in sources.sources.item(i).text() for i in range(sources.sources.count()))
    assert any("Nueva" in tx.sources.item(i).text() for i in range(tx.sources.count()))


def _rows(panel):
    return panel.contents.rowCount() if panel._contents_stack.currentWidget() is panel.contents else 0


def test_well_created_from_transmission_shows_in_the_server_explorer(world):
    w = world
    panel = WitsmlPanel(w["wmls"])
    w["wmls"].connect_to("https://rt.sentinel.mx/witsml", "svc", "clave")
    settle(w, lambda: _rows(panel) == 2)
    reloaded = []
    w["ctrl"].remote_changed.connect(lambda url, key: (reloaded.append((url, key)), panel.reload_node(key)))
    got = []
    w["ctrl"].create_well("", "SWC-W5", "Pozo cinco", got.append)  # por la conexión del panel
    settle(w, lambda: _rows(panel) == 3)
    assert reloaded == [("https://rt.sentinel.mx/witsml", ("root",))]
    assert "SWC-W5" in w["port"].objects[ObjectType.WELL]
