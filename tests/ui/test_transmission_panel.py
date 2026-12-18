import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt  # noqa: E402

from features.transmission.presentation.transmission_panel import COL_MNEM, COL_VALUE, TransmissionPanel  # noqa: E402
from features.wits0_ingestion.domain.destinations import Destination  # noqa: E402
from features.wits0_ingestion.domain.sources import SourceConfig, TransportKind  # noqa: E402
from features.wits0_ingestion.presentation.sources_panel import SourceDialog  # noqa: E402
from tests.ui.test_transmission_ctrl import RT, world  # noqa: E402,F401
from tests.ui.test_wits0_panels import app, spin  # noqa: E402,F401

CHECK = 0


def make(world, **kw):
    c = world["ctrl"]
    c.save_source(SourceConfig("Monitor", TransportKind.UDP, port=1154))
    c.save_source(SourceConfig("Equipo", TransportKind.UDP, profile_name="Depth_RN", destinations=[
        Destination("R", use_panel_connection=False, url=RT.url, user=RT.user, server="rt", well="W", wellbore="B",
                    log="L")], **kw))
    p = TransmissionPanel(c)
    p.select("Equipo")
    return c, p


def checked(p):
    t = p.channel_table
    return [t.item(r, COL_MNEM).text() for r in range(t.rowCount()) if t.item(r, CHECK).checkState() == Qt.CheckState.Checked]


def test_list_shows_transmissions_and_monitor_only(world):
    c, p = make(world)
    texts = [p.sources.item(i).text() for i in range(p.sources.count())]
    assert any("Equipo" in t and "Depth_RN → 1 destino" in t for t in texts)
    assert any("Monitor" in t and "Sin transmisión" in t for t in texts)


def test_cards_summarize_the_four_steps(world):
    c, p = make(world)
    n = len(c.profile("Depth_RN").active())
    assert "UDP" in p.cards["fuente"].value.text()
    assert p.cards["mapeo"].combo.currentData() == "Depth_RN"
    assert p.cards["canales"].value.text() == f"{n} de {n} canales"
    assert p.cards["destinos"].value.text() == "1 destino"


def test_index_curve_is_always_checked(world):
    c, p = make(world)
    index = p.channel_table.item(0, CHECK)
    assert p.channel_table.item(0, COL_MNEM).text() == c.profile("Depth_RN").index_mnemonic
    assert index.checkState() == Qt.CheckState.Checked and not (index.flags() & Qt.ItemFlag.ItemIsEnabled)


def test_unchecking_channels_saves_the_selection(world):
    c, p = make(world)
    p.check_none()
    first = c.profile("Depth_RN").active()[0].mnemonic
    p.set_checked(first, True)
    assert c.source("Equipo").channels == [first]
    assert p.cards["canales"].value.text().startswith("1 de ")
    p.check_all()
    assert c.source("Equipo").channels == []  # todos: se guarda como «todos»


def test_only_with_data_uses_last_frame(world):
    c, p = make(world)
    profile = c.profile("Depth_RN")
    first = profile.active()[0]
    c.frame.emit("Equipo", {profile.index_code: "100", first.code: "5"})
    p.check_with_data()
    assert checked(p) == [profile.index_mnemonic, first.mnemonic]
    row = [p.channel_table.item(r, COL_MNEM).text() for r in range(p.channel_table.rowCount())].index(first.mnemonic)
    assert p.channel_table.item(row, COL_VALUE).text() == "5"


def test_only_with_data_skips_null_only_channels_and_keeps_intermittent_ones(world):
    c, p = make(world)
    profile = c.profile("Depth_RN")
    a, b, d = (ch for ch in profile.active()[:3])
    c.frame.emit("Equipo", {profile.index_code: "100", a.code: "-999.25", b.code: "7", d.code: "-999.25"})
    c.frame.emit("Equipo", {profile.index_code: "101", a.code: "-999.25", b.code: "-999.25", d.code: "-999.25"})
    p.check_with_data()
    # a y d solo traen nulos; b trajo un valor hace una trama
    assert checked(p) == [profile.index_mnemonic, b.mnemonic]


def test_conflict_with_destination_channels_is_warned(world):
    c, p = make(world)
    profile = c.profile("Depth_RN")
    a, b = profile.active()[0].mnemonic, profile.active()[1].mnemonic
    src = c.source("Equipo")
    c.set_destinations("Equipo", [Destination(**{**src.destinations[0].__dict__, "channels": [b]})])
    p.select("Equipo")
    p.check_none()
    p.set_checked(a, True)
    assert "R" in p.channel_warning.text() and b in p.channel_warning.text()


def test_changing_profile_saves_it(world):
    c, p = make(world)
    c.save_profile_by_name("Depth_RN")
    from features.channel_mapping.presentation.mapping_panel import MappingPanel
    MappingPanel(c).create_from_service("Time_RN", "0110")
    c.save_profile_by_name("Time_RN")
    p.select("Equipo")
    combo = p.cards["mapeo"].combo
    combo.setCurrentIndex(combo.findData("Time_RN"))
    assert c.source("Equipo").profile_name == "Time_RN"


def test_open_profile_signal(world):
    c, p = make(world)
    got = []
    p.open_profile.connect(got.append)
    p.cards["mapeo"].button.click()
    assert got == ["Depth_RN"]


def test_destination_table_shows_live_state(world):
    c, p = make(world)
    c.send_state.emit("Equipo", {"destinations": [{
        "name": "R", "server": "svc @ rt", "log": "L", "state": "waiting", "message": "sin red", "sent_rows": 10,
        "pending": 3, "errors": 1, "latency_ms": None, "last_index": "105", "queued_rows": 3, "queued_bytes": 900,
        "oldest": "2026-12-15T10:41:02-06:00", "quarantined": 0, "refused": 0}]})
    t = p.dest_table
    cols = [t.horizontalHeaderItem(i).text() for i in range(t.columnCount())]
    row = {cols[i]: t.item(0, i).text() for i in range(len(cols))}
    assert row["Estado"] == "Esperando para reintentar" and row["Enviadas"] == "10"
    assert row["En cola"].startswith("3 filas") and row["Servidor"] == "● rt"
    assert "105" in t.item(0, cols.index("Enviadas")).toolTip()


def test_remove_destination_saves(world, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    c, p = make(world)
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    p.dest_table.selectRow(0)
    p.remove_destination()
    assert c.source("Equipo").destinations == []


def test_source_dialog_connection_only_keeps_transmission(world):
    c, p = make(world, channels=["ROPA"])
    cfg = c.source("Equipo")
    dlg = SourceDialog(None, ["Depth_RN"], cfg, ["Monitor"], connection_only=True)
    assert not dlg.send_box.isVisibleTo(dlg)
    dlg.port.setValue(2000)
    out = dlg.config()
    assert out.port == 2000 and out.profile_name == "Depth_RN" and out.destinations == cfg.destinations
    assert out.channels == ["ROPA"]


def test_unchecking_everything_is_not_saved_as_all(world):
    c, p = make(world)
    first = c.profile("Depth_RN").active()[0].mnemonic
    p.check_none()
    p.set_checked(first, True)
    p.set_checked(first, False)
    assert c.source("Equipo").channels == [first]
    assert "al menos un canal" in p.channel_warning.text()


def test_first_run_guides_the_steps_in_order(world):
    c = world["ctrl"]
    for s in list(c.sources):
        c.delete_source(s.name)
    p = TransmissionPanel(c)
    p._show()
    marks = {k: m.text() for k, (m, _) in p.empty.rows.items()}
    # El catálogo del fixture ya tiene un servidor y un perfil: falta la fuente.
    assert marks == {"servidor": "✓", "perfil": "✓", "fuente": "○", "destinos": "○"}
    assert p.empty.rows["fuente"][1].objectName() == "Primary"
    assert not p.duplicate_btn.isVisibleTo(p)
    asked = []
    p.open_mapping.connect(lambda: asked.append(True))
    p.empty.rows["perfil"][1].click()
    assert asked == [True]


def test_duplicated_transmission_shares_the_connection_and_says_so(world):
    from tests.ui.test_wits0_panels import spin
    c = world["ctrl"]
    made = []
    from tests.unit.test_pipeline import FakeTransport
    c._factory = lambda cfg: (made.append(FakeTransport()), made[-1])[1]
    c.save_source(SourceConfig("Equipo", TransportKind.TCP_CLIENT, host="10.20.0.12", port=5000))
    c.save_source(SourceConfig("Equipo · Lodos", TransportKind.TCP_CLIENT, host="10.20.0.12", port=5000))
    frames = []
    c.frame.connect(lambda n, f: frames.append(n))
    c.start("Equipo")
    c.start("Equipo · Lodos")
    assert len(made) == 1 and c.shared_with("Equipo · Lodos") == ["Equipo"]
    made[0].on_bytes(b"&&\r\n0110100\r\n!!\r\n")
    assert sorted(frames) == ["Equipo", "Equipo · Lodos"]
    p = TransmissionPanel(c)
    p.select("Equipo · Lodos")
    assert "Comparte la conexión con Equipo" in p.cards["fuente"].detail.text()
    c.stop("Equipo")
    assert not made[0].stopped
    c.stop("Equipo · Lodos")
    assert made[0].stopped
