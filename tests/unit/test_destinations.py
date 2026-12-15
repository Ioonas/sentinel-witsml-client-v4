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
