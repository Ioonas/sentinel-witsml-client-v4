"""Orden de la barra lateral: sigue el dato (fuente → mapeo → transmisión → auditoría) y sus atajos."""
import pytest

pytest.importorskip("PySide6")
from tests.ui.test_wits0_panels import app  # noqa: E402,F401


@pytest.fixture
def window(app, tmp_path, monkeypatch):
    import main
    monkeypatch.setattr(main, "config_path", lambda: tmp_path / "c.json")
    return main.build_window()


def _shortcuts(window):
    return {c.title: c.shortcut for c in window.section_commands()}


def test_sidebar_follows_the_data_path(window):
    names = [window.nav.item(i).text() for i in range(window.nav.count())]
    assert names == ["Fuentes WITS0", "Mapeo de canales", "Transmisión", "Auditoría",
                     "Servidor WMLS", "Configuración"]


@pytest.mark.parametrize("title, shortcut", [
    ("Ir a Fuentes WITS0", "Ctrl+1"),
    ("Ir a Mapeo de canales", "Ctrl+2"),
    ("Ir a Transmisión", "Ctrl+3"),
    ("Ir a Auditoría", "Ctrl+4"),
    ("Ir a Servidor WMLS", "Ctrl+5"),
    ("Ir a Configuración", "Ctrl+6"),
])
def test_each_section_has_its_position_shortcut(window, title, shortcut):
    assert _shortcuts(window)[title] == shortcut


def test_shortcut_opens_the_section_it_names(window):
    commands = {c.title: c for c in window.section_commands()}
    commands["Ir a Transmisión"].run()
    assert window.nav.currentItem().text() == "Transmisión"
    commands["Ir a Servidor WMLS"].run()
    assert window.nav.currentItem().text() == "Servidor WMLS"
    commands["Ir a Configuración"].run()
    assert window.nav.currentItem().text() == "Configuración"


def test_no_shortcut_collides_with_the_app_commands(window):
    window.install_commands(window.section_commands())
    section_keys = {s for s in _shortcuts(window).values() if s}
    other = {"Ctrl+K", "Ctrl+Q", "Ctrl+,", "Ctrl+F", "Ctrl+S", "Ctrl+N", "F5", "F1",
             "Ctrl+Shift+I", "Ctrl+Shift+D", "Ctrl+Shift+R"}
    assert not section_keys & other
