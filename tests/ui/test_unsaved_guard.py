"""Hallazgo 1 de la auditoría: crear o duplicar un perfil no descarta en silencio los cambios sin guardar."""
import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QMessageBox  # noqa: E402

from features.channel_mapping.presentation.mapping_panel import MappingPanel  # noqa: E402
from tests.ui.test_wits0_panels import app, env  # noqa: E402,F401


def _dirty_panel(ctrl):
    p = MappingPanel(ctrl)
    p.create_from_service("Depth_RN", "0110")
    p.channels.item(0, 4).setText("7")  # offset cambiado sin guardar (columna Offset)
    assert p.is_dirty
    return p


def test_template_does_not_replace_unsaved_profile_when_user_cancels(env, monkeypatch):
    _, _, _, ctrl, _, _ = env
    p = _dirty_panel(ctrl)
    before = len(ctrl.profiles)
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Cancel)
    p.create_from_service("Depth_RN", "0110")
    assert len(ctrl.profiles) == before
    assert p.is_dirty and p._current == "Depth_RN"


def test_duplicate_copies_the_saved_profile_not_the_unsaved_edit(env, monkeypatch):
    _, _, _, ctrl, _, _ = env
    p = _dirty_panel(ctrl)
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    p._duplicate()
    copy = ctrl.profile("Depth_RN copia")
    assert copy is not None and copy.channels[0].offset == 0.0
