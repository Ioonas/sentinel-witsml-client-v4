import json

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt  # noqa: E402

from features.channel_mapping.adapters.profile_files import read_profiles  # noqa: E402
from features.channel_mapping.domain.profile_io import FORMAT, plan_import  # noqa: E402
from features.channel_mapping.presentation.import_dialog import ImportDialog  # noqa: E402
from features.channel_mapping.presentation.mapping_panel import MappingPanel  # noqa: E402
from tests.ui.test_wits0_panels import app, env  # noqa: E402,F401
from tests.unit.test_profile_files import make_legacy_db  # noqa: E402


def test_export_selected_and_all(env, tmp_path):
    app, port, wmls, ctrl, transports, store = env
    panel = MappingPanel(ctrl)
    panel.create_from_service("Depth_RN", "0110")
    panel.create_from_service("Time_RN", "0110")
    one, every = tmp_path / "uno.json", tmp_path / "todos.json"
    assert panel.export_to(one, only_current=True) == 1
    assert panel.export_to(every, only_current=False) == 2
    data = json.loads(every.read_text(encoding="utf-8"))
    assert data["format"] == FORMAT and [p["name"] for p in data["profiles"]] == ["Depth_RN", "Time_RN"]


def test_import_dialog_summarizes_and_lets_exclude(env, tmp_path):
    app, port, wmls, ctrl, transports, store = env
    db = tmp_path / "sentinel_store.db"
    make_legacy_db(db)
    plan = plan_import(read_profiles(db), [], [])
    dlg = ImportDialog(None, plan)
    assert dlg.profile_list.count() == 3 and dlg.source_list.count() == 2
    assert "destinos" in dlg.notes.text()
    dlg.profile_list.item(1).setCheckState(Qt.CheckState.Unchecked)
    dlg.source_list.item(1).setCheckState(Qt.CheckState.Unchecked)
    chosen_profiles, chosen_sources = dlg.selection()
    assert [p.name for p in chosen_profiles] == ["Equipo 12 · Perforación", "Cromatógrafo · General"]
    assert [s.name for s in chosen_sources] == ["Equipo 12"]


def test_unchecking_a_profile_used_by_a_chosen_source_warns(env, tmp_path):
    app, port, wmls, ctrl, transports, store = env
    db = tmp_path / "sentinel_store.db"
    make_legacy_db(db)
    dlg = ImportDialog(None, plan_import(read_profiles(db), [], []))
    dlg.profile_list.item(0).setCheckState(Qt.CheckState.Unchecked)
    assert "Equipo 12" in dlg.warning.text() and not dlg.import_btn.isEnabled()


def test_panel_imports_and_saves(env, tmp_path):
    app, port, wmls, ctrl, transports, store = env
    db = tmp_path / "sentinel_store.db"
    make_legacy_db(db)
    panel = MappingPanel(ctrl)
    panel.create_from_service("Depth_RN", "0110")
    plan = plan_import(read_profiles(db), [p.name for p in ctrl.profiles], [s.name for s in ctrl.sources])
    profiles, sources = plan.profiles[:2], plan.sources[:1]
    panel.apply_import([p.profile for p in profiles], sources)
    saved = store.load()
    names = [p.name for p in saved.profiles]
    assert "Equipo 12 · Perforación" in names and "Equipo 12 · Lodos" in names
    assert [s.name for s in saved.sources] == ["Equipo 12"]
    assert panel.profiles.count() == 3


def test_problems_are_visible_without_hovering(env, tmp_path):
    db = tmp_path / "sentinel_store.db"
    make_legacy_db(db)
    dlg = ImportDialog(None, plan_import(read_profiles(db), [], []))
    texts = [dlg.profile_list.item(i).text() for i in range(dlg.profile_list.count())]
    assert "1 canal ·" in texts[0] and "⚠" in texts[2] and "canal" in texts[2].split("⚠")[1]
