import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QMessageBox  # noqa: E402

from features.settings.presentation.servers_group import ServerDialog, ServersGroup  # noqa: E402
from features.wits0_ingestion.domain.destinations import Destination, ServerConfig  # noqa: E402
from features.wits0_ingestion.domain.sources import SourceConfig, TransportKind  # noqa: E402
from tests.ui.test_transmission_ctrl import RT, wait, world  # noqa: E402,F401
from tests.ui.test_wits0_panels import app  # noqa: E402,F401


def test_table_lists_catalog_and_usage(world):
    c = world["ctrl"]
    c.save_source(SourceConfig("Equipo", TransportKind.UDP, destinations=[
        Destination("R", use_panel_connection=False, url=RT.url, user=RT.user, server="rt", well="W", wellbore="B",
                    log="L")]))
    g = ServersGroup(c)
    assert g.table.rowCount() == 1
    assert [g.table.item(0, i).text() for i in range(4)] == ["rt", RT.url, "svc", "Equipo › R"]


def test_dialog_validates_https():
    dlg = ServerDialog(None)
    dlg.name.setText("x")
    dlg.url.setText("http://inseguro/witsml")
    dlg.user.setText("u")
    assert not dlg.save_btn.isEnabled() and "https" in dlg.errors.text()
    dlg.url.setText("https://seguro/witsml")
    assert dlg.save_btn.isEnabled() and dlg.server() == ServerConfig("x", "https://seguro/witsml", "u")


def test_remove_in_use_explains_and_keeps(world, monkeypatch):
    c = world["ctrl"]
    c.save_source(SourceConfig("Equipo", TransportKind.UDP, destinations=[
        Destination("R", use_panel_connection=False, url=RT.url, user=RT.user, server="rt", well="W", wellbore="B",
                    log="L")]))
    shown = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: shown.append(a[2]))
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    g = ServersGroup(c)
    g.table.selectRow(0)
    g.remove()
    assert "Equipo › R" in shown[0] and c.servers


def test_add_and_remove_unused(world, monkeypatch):
    c = world["ctrl"]
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    g = ServersGroup(c)
    g.add_server(ServerConfig("respaldo", "https://respaldo/witsml", "svc"))
    assert g.table.rowCount() == 2
    g.table.selectRow([g.table.item(r, 0).text() for r in range(2)].index("respaldo"))
    g.remove()
    assert [s.name for s in c.servers] == ["rt"]


def test_test_connection_reports_wells(world):
    c = world["ctrl"]
    g = ServersGroup(c)
    g.table.selectRow(0)
    g.test()
    for _ in range(50):
        from tests.ui.test_wits0_panels import spin
        spin(world["app"], c, world["wmls"], 2)
        if "pozos" in g.status.text():
            break
    assert "Conexión correcta" in g.status.text() and "2 pozos" in g.status.text()


def test_new_server_dialog_saves_the_password_too(world, monkeypatch):
    c = world["ctrl"]
    g = ServersGroup(c)

    def fake_exec(dlg):
        dlg.name.setText("respaldo")
        dlg.url.setText("https://respaldo/witsml")
        dlg.user.setText("svc")
        dlg.password.setText("secreta")
        return True

    monkeypatch.setattr(ServerDialog, "exec", fake_exec)
    g._add()
    server = c.server("respaldo")
    assert c.password_for(server) == "secreta" and c.secrets.get(server.secret_key) == "secreta"
    assert "guardada" in g.status.text()


def test_edit_without_password_keeps_the_saved_one(world, monkeypatch):
    c = world["ctrl"]
    monkeypatch.setattr(ServerDialog, "exec", lambda dlg: True)
    g = ServersGroup(c)
    g.table.selectRow(0)
    g._edit()
    assert c.password_for(c.server("rt")) == "clave"
