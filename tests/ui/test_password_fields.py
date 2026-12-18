"""Contraseñas: botón para mostrarla y la de un destino sirve en el explorador (18-dic)."""
import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QLineEdit  # noqa: E402
from features.settings.presentation.servers_group import ServerDialog  # noqa: E402
from features.wits0_ingestion.domain.destinations import Destination, ServerConfig  # noqa: E402
from features.wits0_ingestion.presentation.sources_panel import PasswordDialog  # noqa: E402
from features.witsml_transmission.domain.models import ObjectType  # noqa: E402
from features.witsml_transmission.presentation.witsml_controller import WitsmlController  # noqa: E402
from features.witsml_transmission.presentation.witsml_panel import WitsmlPanel  # noqa: E402
from tests.ui.test_transmission_ctrl import RT, world  # noqa: E402,F401
from tests.ui.test_wits0_panels import app, spin  # noqa: E402,F401
from ui.password import reveal_action  # noqa: E402

DEST = Destination("Principal", use_panel_connection=False, url=RT.url, user=RT.user, server="rt",
                   well="W", wellbore="B", log="L")


def check_reveal(edit: QLineEdit):
    action = reveal_action(edit)
    assert action is not None and "Mostrar" in action.toolTip()
    edit.setText("secreta")
    action.trigger()
    assert edit.echoMode() == QLineEdit.EchoMode.Normal and "Ocultar" in action.toolTip()
    action.trigger()
    assert edit.echoMode() == QLineEdit.EchoMode.Password


def test_destination_password_dialog_can_show_the_password(app):
    dlg = PasswordDialog(None, DEST)
    check_reveal(dlg.password)


def test_server_dialog_can_show_the_password(app):
    dlg = ServerDialog(None)
    check_reveal(dlg.password)


def test_explorer_password_can_be_shown(app):
    panel = WitsmlPanel(WitsmlController(lambda u, n, p: None))
    check_reveal(panel.password)


def test_password_hides_again_when_the_dialog_closes(app):
    dlg = PasswordDialog(None, DEST)
    dlg.show()
    reveal_action(dlg.password).trigger()
    assert dlg.password.echoMode() == QLineEdit.EchoMode.Normal
    dlg.reject()
    assert dlg.password.echoMode() == QLineEdit.EchoMode.Password


def test_password_saved_on_a_destination_is_used_by_the_explorer(world):
    w = world
    c = w["ctrl"]
    c.secrets.delete(RT.secret_key)
    port = w["port"]
    opened = []
    wmls = WitsmlController(lambda url, user, pwd: (opened.append((url, user, pwd)), port)[1])
    panel = WitsmlPanel(wmls, defaults=c)
    panel.server_combo.setCurrentIndex(panel.server_combo.findData("rt"))
    assert panel.password.placeholderText() == "Contraseña"
    c.set_password(DEST, "desde-el-destino", True)       # «Contraseña…» del destino en Transmisión
    spin(w["app"], c, wmls)
    assert "Guardada" in panel.password.placeholderText()  # el explorador se entera sin reabrir
    panel.connect_btn.click()
    spin(w["app"], c, wmls)
    assert wmls.is_connected and opened[-1] == (RT.url, RT.user, "desde-el-destino")


def test_session_only_password_also_works_in_the_explorer(world):
    w = world
    c = w["ctrl"]
    c.secrets.delete(RT.secret_key)
    c.set_password(DEST, "solo-esta-sesion", False)
    panel = WitsmlPanel(WitsmlController(lambda u, n, p: w["port"]), defaults=c)
    panel.server_combo.setCurrentIndex(panel.server_combo.findData("rt"))
    assert panel._saved_password() == "solo-esta-sesion"


def test_every_password_field_has_the_reveal_button():
    import pathlib
    import re
    root = pathlib.Path(__file__).resolve().parents[2]
    for path in list((root / "features").rglob("*.py")) + list((root / "ui").rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        fields = len(re.findall(r"setEchoMode\(QLineEdit\.EchoMode\.Password\)", text))
        if path.name != "password.py" and fields:
            assert text.count("add_reveal(") >= fields, path.name
