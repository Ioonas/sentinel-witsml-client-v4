"""Navegación y comandos: barra de menús, atajos y paleta Ctrl+K."""
import pytest

pytest.importorskip("PySide6")
from PySide6.QtGui import QKeySequence  # noqa: E402
from PySide6.QtWidgets import QLabel  # noqa: E402
from tests.ui.test_wits0_panels import app  # noqa: E402,F401
from ui.command_palette import CommandPalette  # noqa: E402
from ui.commands import Command  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402


def window(app):
    sections = [("Servidor WMLS", QLabel("a")), ("Transmisión", QLabel("b")), ("Configuración", QLabel("c"))]
    return MainWindow(sections)


def test_menu_bar_groups_commands_with_their_shortcuts(app):
    w = window(app)
    ran = []
    w.install_commands([
        Command("Iniciar todas las fuentes", "Conexión", "Ctrl+Shift+I", lambda: ran.append("start")),
        Command("Detener todas las fuentes", "Conexión", "Ctrl+Shift+D", lambda: ran.append("stop")),
        Command("Guía de primeros pasos", "Ayuda", "F1", lambda: ran.append("guide")),
    ])
    menus = {a.text(): a.menu() for a in w.menuBar().actions()}
    assert {"Conexión", "Ayuda"} <= set(menus)
    actions = {a.text(): a for a in menus["Conexión"].actions()}
    assert actions["Iniciar todas las fuentes"].shortcut() == QKeySequence("Ctrl+Shift+I")
    actions["Iniciar todas las fuentes"].trigger()
    assert ran == ["start"]


def test_ctrl_number_goes_to_the_section_in_that_position(app):
    w = window(app)
    w.install_commands(w.section_commands())
    w.show()
    app.processEvents()
    sections = {c.title: c for c in w.section_commands()}
    assert sections["Ir a Configuración"].shortcut == "Ctrl+3"
    sections["Ir a Configuración"].run()
    assert w.nav.currentRow() == 2


def test_palette_lists_everything_when_empty_and_filters_while_typing(app):
    commands = [Command("Ir a Transmisión", "Vista", "", lambda: None),
                Command("Iniciar todas las fuentes", "Conexión", "", lambda: None),
                Command("Preferencias", "Herramientas", "Ctrl+,", lambda: None)]
    palette = CommandPalette(commands)
    assert palette.results().count() == 3
    palette.search.setText("iniciar")
    titles = [palette.results().item(i).text() for i in range(palette.results().count())]
    assert titles == ["Iniciar todas las fuentes"]


def test_palette_matches_group_names_too(app):
    palette = CommandPalette([Command("Guía de primeros pasos", "Ayuda", "F1", lambda: None),
                              Command("Preferencias", "Herramientas", "", lambda: None)])
    palette.search.setText("ayuda")
    assert palette.results().count() == 1


def test_enter_runs_the_first_result_and_closes(app):
    ran = []
    palette = CommandPalette([Command("Preferencias", "Herramientas", "", lambda: ran.append("prefs")),
                              Command("Guía", "Ayuda", "", lambda: ran.append("guide"))])
    palette.show()
    palette.search.setText("guía")
    palette.search.returnPressed.emit()
    assert ran == ["guide"]
    assert not palette.isVisible()


def test_ctrl_k_opens_the_palette(app):
    w = window(app)
    w.install_commands([Command("Preferencias", "Herramientas", "Ctrl+,", lambda: None)])
    w.open_palette()
    palette = w.findChild(CommandPalette)
    assert palette is not None and palette.isVisible()
    palette.close()


def test_a_command_without_shortcut_still_appears_in_the_palette(app):
    palette = CommandPalette([Command("Mostrar la guía", "Ayuda", "", lambda: None)])
    assert palette.results().count() == 1


class FakeWits0:
    def __init__(self, names, running):
        from types import SimpleNamespace
        self.sources = [SimpleNamespace(name=n) for n in names]
        self._running = list(running)
        self.calls = []

    def running_names(self):
        return list(self._running)

    def start(self, name):
        self.calls.append(("start", name))

    def stop(self, name, manual=True):
        self.calls.append(("stop", name, manual))


def command_named(commands, title):
    return next(c for c in commands if c.title == title)


def test_stop_all_by_hand_marks_sources_so_they_do_not_resume(app):
    import main
    w = window(app)
    fake = FakeWits0(["A", "B"], running=["A"])
    commands = main._commands(w, fake)
    command_named(commands, "Detener todas las fuentes").run()
    assert fake.calls == [("stop", "A", True)]


def test_reconnect_restarts_only_running_sources(app):
    import main
    w = window(app)
    fake = FakeWits0(["A", "B"], running=["B"])
    command_named(main._commands(w, fake), "Reconectar las fuentes activas").run()
    assert fake.calls == [("stop", "B", False), ("start", "B")]


def test_start_all_asks_the_controller_for_every_source(app):
    import main
    w = window(app)
    fake = FakeWits0(["A", "B"], running=[])
    command_named(main._commands(w, fake), "Iniciar todas las fuentes").run()
    assert fake.calls == [("start", "A"), ("start", "B")]


def test_palette_shows_the_shortcut_on_the_row_not_only_in_a_tooltip(app):
    palette = CommandPalette([Command("Ir a Servidor WMLS", "Navegación", "Ctrl+5", lambda: None)])
    assert "Ctrl+5" in palette.results().item(0).text()
