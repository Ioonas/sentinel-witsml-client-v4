import pytest

pytest.importorskip("PySide6")
from features.transmission.presentation.destination_editor import DestinationEditor  # noqa: E402
from features.wits0_ingestion.domain.destinations import Destination  # noqa: E402
from features.wits0_ingestion.domain.sources import SourceConfig, TransportKind  # noqa: E402
from tests.ui.test_transmission_ctrl import RT, world  # noqa: E402,F401
from tests.ui.test_wits0_panels import app  # noqa: E402,F401


def source(world, **kw):
    c = world["ctrl"]
    c.save_source(SourceConfig("Equipo", TransportKind.UDP, profile_name="Depth_RN", **kw))
    return c.source("Equipo")


def test_catalog_server_fills_url_and_user(world):
    ed = DestinationEditor(None, world["ctrl"], source(world))
    ed.name.setText("Respaldo")
    ed.server_combo.setCurrentIndex(ed.server_combo.findData("rt"))
    ed.set_location("W", "B", "L9", "Tiempo real", "Pozo uno", "Agujero")
    d = ed.destination()
    assert (d.use_panel_connection, d.server, d.url, d.user) == (False, "rt", RT.url, RT.user)
    assert (d.well, d.wellbore, d.log, d.log_name) == ("W", "B", "L9", "Tiempo real")
    assert "Pozo uno › Agujero › Tiempo real" in ed.location.text()
    assert ed.save_btn.isEnabled() and "guardada" in ed.password_state.text()


def test_the_only_catalog_server_is_preselected_unless_the_panel_is_connected(world):
    ed = DestinationEditor(None, world["ctrl"], source(world))
    assert ed.server_combo.currentData() == "rt" and ed.name.text() == "Principal"
    world["wmls"].connect_to("https://panel", "u", "p")
    world["wmls"].wait()
    world["app"].processEvents()
    ed = DestinationEditor(None, world["ctrl"], source(world))
    assert ed.server_combo.currentData() == "" and ed.destination().use_panel_connection


def test_channels_inherit_or_own(world):
    c = world["ctrl"]
    src = source(world)
    first = c.profile("Depth_RN").active()[0].mnemonic
    ed = DestinationEditor(None, c, src, Destination("R", well="W", wellbore="B", log="L"))
    assert ed.inherit_channels.isChecked() and ed.destination().channels == []
    ed.own_channels.setChecked(True)
    ed.check_only([first])
    assert ed.destination().channels == [first]


def test_missing_location_and_duplicate_name_block_saving(world):
    src = source(world, destinations=[Destination("Principal", well="W", wellbore="B", log="L")])
    ed = DestinationEditor(None, world["ctrl"], src)
    ed.name.setText("Principal")
    assert not ed.save_btn.isEnabled()
    assert "Ya hay un destino" in ed.errors.text() and "pozo" in ed.errors.text()


def test_editing_keeps_values(world):
    d = Destination("R", use_panel_connection=False, url=RT.url, user=RT.user, server="rt", well="W", wellbore="B",
                    log="L", log_name="RT", depth_offset=2.5, enabled=False)
    src = source(world, destinations=[d])
    ed = DestinationEditor(None, world["ctrl"], src, d)
    assert ed.destination() == d and ed.save_btn.isEnabled()


def test_destination_units_are_shown_and_can_be_cleared(world):
    from features.transmission.presentation.destination_editor import DestinationEditor
    from features.wits0_ingestion.domain.destinations import Destination
    d = Destination("Cliente", well="W", wellbore="B", log="L", units={"ROPA": "s/m"})
    ed = DestinationEditor(None, world["ctrl"], source(world), d)
    assert not ed.units_row.isHidden() and "ROPA en s/m" in ed.units_label.text()
    assert ed.destination().units == {"ROPA": "s/m"}
    ed.clear_units_btn.click()
    assert ed.destination().units == {} and ed.units_row.isHidden()


def test_new_destination_suggests_name_and_server():
    from features.transmission.presentation.destination_editor import DestinationEditor
    from features.wits0_ingestion.domain.destinations import Destination
    from features.wits0_ingestion.domain.sources import SourceConfig, TransportKind
    src = SourceConfig("Equipo", TransportKind.UDP, profile_name="p")
    assert DestinationEditor.suggest_name(src) == "Principal"
    src.destinations = [Destination("Principal")]
    assert DestinationEditor.suggest_name(src) == "Respaldo"
    src.destinations.append(Destination("Respaldo"))
    assert DestinationEditor.suggest_name(src) == ""

    class Ctl:
        def __init__(self, servers, last="", connected=False):
            from types import SimpleNamespace
            self.servers = [SimpleNamespace(name=n) for n in servers]
            self.config = SimpleNamespace(settings=SimpleNamespace(last_server=last))
            self.wmls = SimpleNamespace(is_connected=connected)

    assert DestinationEditor.suggest_server(Ctl(["rt"])) == "rt"
    assert DestinationEditor.suggest_server(Ctl(["rt"], connected=True)) == ""
    assert DestinationEditor.suggest_server(Ctl(["rt", "b"], last="b")) == "b"
    assert DestinationEditor.suggest_server(Ctl(["rt", "b"], last="borrado")) == ""


def test_new_destination_explains_the_next_step_without_red_uid_errors(world):
    ed = DestinationEditor(None, world["ctrl"], source(world))
    assert "Elegir en el servidor" in ed.errors.text() and "UID" not in ed.errors.text()
    assert ed.errors.objectName() == "Muted" and not ed.save_btn.isEnabled()
