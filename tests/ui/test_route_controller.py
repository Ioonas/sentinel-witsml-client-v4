import json

import pytest

pytest.importorskip("PySide6")
from features.channel_mapping.domain.routing import ChannelRoute  # noqa: E402
from shared.config_store import ConfigStore  # noqa: E402
from shared.licensing import FixedGate, Module  # noqa: E402
from tests.ui.test_destinations_ui import PRINCIPAL, source, world  # noqa: E402,F401
from tests.ui.test_wits0_panels import app  # noqa: E402,F401


def test_routes_round_trip_through_the_config_file(world, tmp_path):
    w = world
    w["ctrl"].save_source(source(PRINCIPAL))
    msg = w["ctrl"].set_routes("Equipo", [ChannelRoute("0113", "0141", "min/m")])
    assert "0113" in msg and "0141" in msg
    reloaded = ConfigStore(w["ctrl"].store.path).load()
    assert reloaded.sources[0].routes == [ChannelRoute("0113", "0141", "min/m")]
    assert w["ctrl"].source("Equipo").physical("0113") == "0141"
    assert w["ctrl"].source("Equipo").physical("0116") == "0116"


def test_old_config_without_routes_loads(tmp_path):
    data = {"version": 3, "sources": [{"name": "Viejo", "kind": "udp", "port": 1153}]}
    (tmp_path / "c.json").write_text(json.dumps(data), encoding="utf-8")
    cfg = ConfigStore(tmp_path / "c.json").load()
    assert cfg.sources[0].routes == []


def test_set_routes_rejects_errors_and_reports_warnings(world):
    w = world
    w["ctrl"].save_source(source(PRINCIPAL))
    with pytest.raises(ValueError, match="4 dígitos"):
        w["ctrl"].set_routes("Equipo", [ChannelRoute("0113", "141")])
    msg = w["ctrl"].set_routes("Equipo", [ChannelRoute("0113", "0116")])
    assert "Atención" in msg and "WOBA" in msg


def test_license_needed_only_for_new_routes(world):
    w = world
    w["ctrl"].save_source(source(PRINCIPAL))
    w["ctrl"].set_routes("Equipo", [ChannelRoute("0113", "0141")])
    w["ctrl"].gate = FixedGate({Module.CORE})
    with pytest.raises(ValueError, match="licencia"):
        w["ctrl"].set_routes("Equipo", [ChannelRoute("0113", "0141"), ChannelRoute("0116", "0142")])
    w["ctrl"].set_routes("Equipo", [])  # quitar siempre se puede
    assert w["ctrl"].source("Equipo").routes == []


def test_destination_feeder_reads_the_physical_code(world):
    w = world
    w["ctrl"].save_source(source(PRINCIPAL))
    w["ctrl"].set_routes("Equipo", [ChannelRoute("0113", "0141")])
    profile = w["ctrl"].profile("Depth_RN")
    sender = w["ctrl"]._sender(PRINCIPAL, profile, "Equipo")
    codes = {c.mnemonic: c.code for c in sender.feeder.profile.channels}
    assert codes["ROPA"] == "0141" and codes["WOBA"] == "0116"
