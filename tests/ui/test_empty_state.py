"""Estado vacío: icono, diagnóstico y un botón con el paso siguiente."""
import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QLabel  # noqa: E402
from tests.ui.test_wits0_panels import app  # noqa: E402,F401
from ui.empty_state import EmptyState  # noqa: E402


def test_diagnosis_is_shown_and_styled_as_empty_state(app):
    box = EmptyState("No hay perfiles de mapeo.", "sliders-horizontal")
    label = box.findChild(QLabel, "EmptyState")
    assert label is not None and label.text() == "No hay perfiles de mapeo."
    assert label.wordWrap()


def test_settext_updates_the_diagnosis(app):
    box = EmptyState("", "server")
    box.setText("Cargando…")
    assert box.text() == "Cargando…"


def test_without_action_the_button_is_hidden(app):
    box = EmptyState("Nada.", "info")
    assert box.button.isHidden()


def test_action_button_runs_the_callback(app):
    seen = []
    box = EmptyState("No hay fuentes.", "radio-tower")
    box.setAction("Nueva fuente", lambda: seen.append("ok"))
    assert not box.button.isHidden() and box.button.text() == "Nueva fuente"
    box.button.click()
    assert seen == ["ok"]


def test_changing_the_action_replaces_the_callback(app):
    seen = []
    box = EmptyState("x", "info")
    box.setAction("Uno", lambda: seen.append("uno"))
    box.setAction("Dos", lambda: seen.append("dos"))
    box.button.click()
    assert seen == ["dos"]
