"""Explorador: servidores del catálogo, Vista que no muestra objetos borrados y vistas mejoradas (18-dic)."""
import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QPointF  # noqa: E402
from features.object_viewer.domain.view_data import Interval, lith_name  # noqa: E402
from features.object_viewer.presentation.views import _fmt, MudLogColumnView  # noqa: E402
from features.wits0_ingestion.domain.destinations import ServerConfig  # noqa: E402
from features.witsml_transmission.domain.models import ObjectType  # noqa: E402
from features.witsml_transmission.domain.readers import ObjectId  # noqa: E402
from features.witsml_transmission.presentation.witsml_controller import WitsmlController  # noqa: E402
from features.witsml_transmission.presentation.witsml_panel import WitsmlPanel  # noqa: E402
from tests.ui.test_server_explorer import names, world  # noqa: E402
from tests.ui.test_witsml_panel import app, settle, setup  # noqa: E402,F401
from tests.unit.fakes import FakeWmls  # noqa: E402


class Catalog:
    """Lo que el explorador usa del controlador de transmisión: el catálogo y sus contraseñas."""
    from PySide6.QtCore import QObject, Signal

    def __init__(self):
        from types import SimpleNamespace
        self.config = SimpleNamespace(server_url="", server_user="")
        self.servers = [ServerConfig("Sentinel RT", "https://rt.sentinel.mx/witsml", "wcat"),
                        ServerConfig("Respaldo", "https://respaldo.mx/witsml", "svc")]
        self.saved = {"https://rt.sentinel.mx/witsml|wcat": "clave-guardada"}
        self.remembered = []

    def password_for(self, server):
        return self.saved.get(server.secret_key)

    def remember_server(self, url, user):
        self.remembered.append((url, user))


def catalog_panel(app):
    port = FakeWmls()
    port.objects[ObjectType.WELL]["W1"] = ("", "")
    opened = []

    def factory(url, user, pwd):
        opened.append((url, user, pwd))
        return port

    c = WitsmlController(factory)
    cat = Catalog()
    return port, c, WitsmlPanel(c, defaults=cat), cat, opened


def test_catalog_servers_are_offered_and_connect_with_the_saved_password(app):
    port, c, panel, cat, opened = catalog_panel(app)
    items = [panel.server_combo.itemText(i) for i in range(panel.server_combo.count())]
    assert items[0] == "Otro servidor (escribir)" and items[1] == "Sentinel RT · wcat"
    panel.server_combo.setCurrentIndex(1)
    assert panel.url.text() == "https://rt.sentinel.mx/witsml" and panel.user.text() == "wcat"
    assert "Guardada" in panel.password.placeholderText() and panel.url.isHidden()
    panel.connect_btn.click()
    settle(app, c)
    assert c.is_connected and opened == [("https://rt.sentinel.mx/witsml", "wcat", "clave-guardada")]
    assert "Sentinel RT" in panel.conn_summary_label.text()


def test_catalog_server_without_saved_password_asks_for_it(app):
    port, c, panel, cat, opened = catalog_panel(app)
    panel.server_combo.setCurrentIndex(2)
    assert panel.password.placeholderText() == "Contraseña"
    panel.connect_btn.click()
    assert not c.is_connected and "secreto" in panel.message.text.text()


def test_other_server_keeps_manual_entry(app):
    port, c, panel, cat, opened = catalog_panel(app)
    panel.server_combo.setCurrentIndex(1)
    panel.server_combo.setCurrentIndex(0)
    assert not panel.url.isHidden() and panel.password.placeholderText() == "Contraseña"


def test_catalog_list_follows_changes_in_configuration(app):
    port, c, panel, cat, opened = catalog_panel(app)
    cat.servers.append(ServerConfig("Cliente", "https://cliente.mx/witsml", "x"))
    panel.reload_servers()
    assert any("Cliente" in panel.server_combo.itemText(i) for i in range(panel.server_combo.count()))


# ---- Vista: nunca un objeto que ya no existe ----------------------------------------------------

def _viewing(setup):
    app, port, controller, panel = world(setup)
    panel.navigate(("group", "log", "W1", "B1"))
    settle(app, controller)
    panel.contents.selectRow(0)
    settle(app, controller)
    panel.open_view()
    settle(app, controller)
    assert panel._view_item is not None and panel._view_item.uid == "L1"
    return app, port, controller, panel


def test_deleting_the_viewed_object_clears_the_view(setup):
    app, port, controller, panel = _viewing(setup)
    panel.viewer.follow.setChecked(True)
    controller.delete(panel._selected)
    settle(app, controller)
    assert panel._view_item is None and not panel._follow_timer.isActive()
    assert "se borró" in panel.viewer.empty.text()


def test_deleting_the_wellbore_of_the_viewed_log_clears_the_view(setup):
    app, port, controller, panel = _viewing(setup)
    panel._on_deleted(ObjectId("wellbore", "B1", "Agujero", "W1"))
    assert panel._view_item is None


def test_object_deleted_elsewhere_disappears_on_refresh(setup):
    app, port, controller, panel = _viewing(setup)
    del port.objects[ObjectType.LOG]["L1"]
    panel.refresh_folder()
    settle(app, controller)
    assert panel._view_item is None and "ya no está" in panel.viewer.empty.text()


def test_leaving_the_folder_clears_the_view(setup):
    app, port, controller, panel = _viewing(setup)
    panel.go_up()
    settle(app, controller)
    assert panel._view_item is None and panel.viewer.current() is panel.viewer.empty_page


def test_view_error_for_missing_object_stops_following(setup):
    app, port, controller, panel = _viewing(setup)
    panel.viewer.follow.setChecked(True)
    panel._on_view(panel._view_item, ("error", "WMLS_GetFromStore(log) falló con código -433: el objeto no existe"))
    assert panel._view_item is None and not panel.viewer.follow.isChecked()
    assert "ya no existe" in panel.viewer.empty.text()


# ---- vistas -----------------------------------------------------------------------------------

def test_scale_numbers_are_readable():
    assert _fmt(17500.0) == "17 500" and _fmt(0.0123) == "0.0123" and _fmt(12.5) == "12.5"
    assert _fmt(-1234567.0) == "−1 234 567" and _fmt(None) == "—"


def test_lithology_names_in_spanish():
    assert lith_name("sandstone") == "Arenisca" and lith_name("shale") == "Lutita"
    assert lith_name("limestone") == "Caliza" and lith_name("Dolomite") == "Dolomía"
    assert lith_name("xyz") == "xyz" and lith_name("") == "Sin tipo"


def test_mudlog_has_a_legend_and_spanish_tooltip(app):
    v = MudLogColumnView()
    v.resize(600, 400)
    v.set_intervals([Interval(100, 110, [("sandstone", 60), ("shale", 40)], "fina"),
                     Interval(110, 130, [("limestone", 100)], "")])
    assert [name for name, _ in v.legend()] == ["Arenisca", "Lutita", "Caliza"]
    assert "Arenisca 60%" in v.interval_text(0)


def test_trajectory_hover_reads_the_nearest_station(app):
    from features.witsml_transmission.presentation.growing_dialogs import SurveyPreview
    v = SurveyPreview()
    v.resize(700, 400)
    pts = [(0.0, 0.0, 0.0, 0.0), (10.0, 10.0, 100.0, 14.1), (30.0, 30.0, 190.0, 42.4)]
    v.set_points(pts, "m", md=[0.0, 100.0, 200.0])
    target = v.screen_point(1, 2)  # perfil, estación 2
    k = v.station_at(target)
    assert k == 2 and "MD 200" in v.station_text(k) and "TVD 190" in v.station_text(k)
    assert v.station_at(QPointF(-50, -50)) is None
