import json

import httpx
import pytest

from features.channel_mapping.domain.mapping import ChannelMapping, MappingProfile
from features.wits0_ingestion.domain.destinations import Destination, SendPolicy
from features.wits0_ingestion.domain.sources import SourceConfig, TransportKind
from features.witsml_transmission.adapters.httpx_wmls_client import WmlsHttpError
from features.witsml_transmission.application.errors import WmlsError
from shared.config_store import ConfigStore

PROFILE = MappingProfile(name="P", index_kind="depth", index_code="0110", index_mnemonic="DMEA", index_unit="m",
                         channels=[ChannelMapping("0113", "ROPA", "m/h"), ChannelMapping("0116", "WOBA", "Mgf")])


def dest(**kw):
    base = dict(name="Respaldo", use_panel_connection=False, url="https://otro/witsml", user="svc",
                well="W", wellbore="B", log="L")
    base.update(kw)
    return Destination(**base)


def test_valid_destination():
    assert dest().errors(PROFILE) == []
    assert dest(use_panel_connection=True, url="", user="").errors(PROFILE) == []


@pytest.mark.parametrize("change,needle", [
    (dict(log=""), "log"),
    (dict(well=""), "pozo"),
    (dict(url="http://otro/witsml"), "https"),
    (dict(user=""), "usuario"),
    (dict(channels=["ROPA", "XYZ"]), "XYZ"),
    (dict(name=""), "nombre"),
])
def test_destination_errors(change, needle):
    assert needle.lower() in " ".join(dest(**change).errors(PROFILE)).lower()


def test_depth_offset_only_for_depth_logs():
    timed = MappingProfile(name="T", index_kind="time", index_code="", index_mnemonic="TIME", index_unit="")
    assert "profundidad" in " ".join(dest(depth_offset=5).errors(timed)).lower()


def test_subset_keeps_only_chosen_channels():
    assert [c.mnemonic for c in PROFILE.subset(["ROPA"]).active()] == ["ROPA"]
    assert PROFILE.subset([]) == PROFILE


def test_server_label():
    assert dest().server_label() == "svc @ otro"
    assert "panel" in dest(use_panel_connection=True).server_label().lower()


def test_old_config_migrates_to_principal_destination(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"sources": [{
        "name": "Equipo", "kind": "tcp_client", "profile_name": "P", "target_well": "W", "target_wellbore": "B",
        "target_log": "L", "target_log_name": "RT"}]}), encoding="utf-8")
    source = ConfigStore(path).load().sources[0]
    assert len(source.destinations) == 1
    d = source.destinations[0]
    assert (d.name, d.use_panel_connection, d.well, d.wellbore, d.log, d.log_name) == \
        ("Principal", True, "W", "B", "L", "RT")


def test_destinations_round_trip_without_passwords(tmp_path):
    store = ConfigStore(tmp_path / "config.json")
    cfg = store.load()
    cfg.sources.append(SourceConfig("Equipo", TransportKind.UDP, destinations=[dest(channels=["ROPA"], depth_offset=1.5)]))
    store.save(cfg)
    text = (tmp_path / "config.json").read_text(encoding="utf-8")
    assert "password" not in text.lower()
    # Al cargar, el destino queda enlazado al catálogo de servidores (entrada con el nombre del host).
    assert store.load().sources[0].destinations == [dest(channels=["ROPA"], depth_offset=1.5, server="otro")]


def test_policy_classifies_failures():
    policy = SendPolicy()
    assert policy.classify(WmlsHttpError(401, "x")).kind == "auth"
    assert policy.classify(WmlsHttpError(403, "x")).kind == "auth"
    busy = policy.classify(WmlsHttpError(429, "x", retry_after=7))
    assert busy.kind == "busy" and busy.wait_s == 7
    assert policy.classify(WmlsError("WMLS_UpdateInStore(log)", -1056, "orden")).kind == "data"


def test_policy_backs_off_exponentially_up_to_60s():
    policy = SendPolicy()
    waits = [policy.classify(httpx.ConnectError("caído")).wait_s for _ in range(8)]
    assert waits[:4] == [2, 4, 8, 16] and max(waits) == 60
    policy.reset()
    assert policy.classify(httpx.ReadTimeout("lento")).wait_s == 2
    assert policy.classify(WmlsHttpError(503, "x")).kind == "busy"


# ---- unidades propias del destino ------------------------------------------------------

from datetime import datetime, timezone  # noqa: E402

from features.channel_mapping.domain.mapping import build_row, convert_rows, for_destination  # noqa: E402

NOW = datetime(2026, 12, 17, tzinfo=timezone.utc)
P2 = MappingProfile("P", "depth", "0110", "DMEA", "m", [
    ChannelMapping("0121", "SPPA", "Pa", source_unit="kPa", offset=1000),
    ChannelMapping("0133", "MTOA", "degC", offset=-0.8),
    ChannelMapping("0113", "ROPA", "m/h")])


def test_destination_units_convert_after_the_profile_rule():
    p = for_destination(P2, {"SPPA": "psi", "MTOA": "degF"})
    row = build_row(p, {"0110": "1", "0121": "100", "0133": "50", "0113": "-999.25"}, NOW)
    pa = 100 * 1000 + 1000                      # lo que envía el perfil, en Pa
    assert float(row[1]) == pytest.approx(pa / 6894.757, rel=1e-9)
    assert float(row[2]) == pytest.approx((50 - 0.8) * 1.8 + 32, rel=1e-9)
    assert row[3] == ""                         # el nulo sigue nulo
    assert [c.unit for c in p.channels] == ["psi", "degF", "m/h"]


def test_destination_unit_must_be_compatible_and_known():
    d = dest(units={"SPPA": "m", "XXX": "psi"})
    errs = " ".join(d.errors(P2))
    assert "SPPA" in errs and "magnitud" in errs and "XXX" in errs


def test_convert_rows_changes_only_the_named_columns_and_keeps_nulls():
    rows = [["1", "101000", "49.2", "5"], ["2", "", "50", "6"]]
    out = convert_rows(rows, ["DMEA", "SPPA", "MTOA", "ROPA"], {"SPPA": ("Pa", "psi")})
    assert float(out[0][1]) == pytest.approx(101000 / 6894.757, rel=1e-9) and out[1][1] == ""
    assert out[0][2:] == ["49.2", "5"] and out[0][0] == "1"


def test_destination_units_survive_saving(tmp_path):
    store = ConfigStore(tmp_path / "c.json")
    cfg = store.load()
    cfg.sources.append(SourceConfig("E", TransportKind.UDP, destinations=[dest(units={"SPPA": "psi"})]))
    store.save(cfg)
    assert store.load().sources[0].destinations[0].units == {"SPPA": "psi"}
