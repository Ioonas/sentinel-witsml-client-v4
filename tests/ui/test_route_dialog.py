import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QItemSelectionModel  # noqa: E402

from features.channel_mapping.domain.routing import ChannelRoute  # noqa: E402
from features.transmission.presentation.transmission_panel import (  # noqa: E402
    CHANNEL_COLUMNS, COL_MNEM, COL_PHYS, COL_VALUE,
)
from tests.ui.test_transmission_ctrl import world  # noqa: E402,F401
from tests.ui.test_transmission_panel import make  # noqa: E402
from tests.ui.test_wits0_panels import app  # noqa: E402,F401


def row_of(p, mnemonic):
    t = p.channel_table
    return [t.item(r, COL_MNEM).text() for r in range(t.rowCount())].index(mnemonic)


def select(p, *mnemonics):
    t = p.channel_table
    t.clearSelection()
    for m in mnemonics:
        t.selectionModel().select(t.model().index(row_of(p, m), 0),
                                  QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows)


def test_column_shows_where_each_channel_arrives(world):
    c, p = make(world)
    c.set_routes("Equipo", [ChannelRoute("0113", "0141")])
    p.select("Equipo")
    assert "Llega en" in CHANNEL_COLUMNS
    cell = p.channel_table.item(row_of(p, "ROPA"), COL_PHYS)
    assert cell.text() == "⇄ 0141" and "0113" in cell.toolTip() and "0141" in cell.toolTip()
    assert p.channel_table.item(row_of(p, "WOBA"), COL_PHYS).text() == "0116"


def test_live_value_comes_from_the_physical_code(world):
    c, p = make(world)
    c.set_routes("Equipo", [ChannelRoute("0113", "0141")])
    p.select("Equipo")
    c.frame.emit("Equipo", {"0110": "100", "0141": "21.3", "0113": "999"})
    assert p.channel_table.item(row_of(p, "ROPA"), COL_VALUE).text() == "21.3"


def test_route_dialog_for_selected_channels_validates_and_saves(world):
    c, p = make(world)
    c.frame.emit("Equipo", {"0110": "100", "0150": "21.3", "0116": "4"})  # 0150 no está en Depth_RN
    assert not p.route_btn.isEnabled()
    select(p, "ROPA", "WOBA")
    assert p.route_btn.isEnabled()
    dlg = p.route_dialog()
    assert dlg.mnemonics() == ["ROPA", "WOBA"]
    assert any(text.startswith("0150 · 21.3") for text in dlg.suggestions())
    dlg.set_physical(0, "141")
    assert not dlg.apply_btn.isEnabled() and "4 dígitos" in dlg.message.text()
    dlg.set_physical(0, "0150")
    assert dlg.apply_btn.isEnabled() and dlg.table.item(0, 3).text().startswith("21.3")
    dlg.set_physical(1, "0150")
    assert dlg.apply_btn.isEnabled() and "varias curvas" in dlg.message.text()
    dlg.set_physical(1, "0116")  # el suyo: sin re-enrutar
    p.apply_route_dialog(dlg)
    assert c.source("Equipo").routes == [ChannelRoute("0113", "0150")]


def test_from_unit_offers_only_compatible_units(world):
    c, p = make(world)
    select(p, "WOBA")  # en Depth_RN, WOBA está en kg
    dlg = p.route_dialog()
    units = dlg.unit_options(0)
    assert units[0] == "" and "lbm" in units and "kPa" not in units  # vacío: la unidad del perfil


def test_clear_routes_for_selected_channels(world):
    c, p = make(world)
    c.set_routes("Equipo", [ChannelRoute("0113", "0141"), ChannelRoute("0116", "0142")])
    p.select("Equipo")
    select(p, "ROPA")
    p.clear_routes()
    assert c.source("Equipo").routes == [ChannelRoute("0116", "0142")]


def test_context_menu_offers_routing(world):
    c, p = make(world)
    select(p, "ROPA")
    texts = [a.text() for a in p.channel_menu().actions()]
    assert "Re-enrutar…" in texts and "Quitar re-enrutamiento" in texts
