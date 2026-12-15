from features.channel_mapping.domain.mapping import ChannelMapping, MappingProfile
from features.wits0_ingestion.domain.destinations import Destination, ServerConfig, effective_channels
from features.wits0_ingestion.domain.sources import SourceConfig, TransportKind
from shared.config_store import AppConfig, ConfigStore, link_servers

PROFILE = MappingProfile("p", "depth", "0110", "DMEA", "m", [
    ChannelMapping("0113", "ROPA", "m/h"), ChannelMapping("0116", "WOBA", "klbf"), ChannelMapping("0121", "HKLA", "klbf")])


def dest(name, url="", user="", **kw):
    return Destination(name, use_panel_connection=not url, url=url, user=user, well="W", wellbore="B", log="L", **kw)


def test_migration_groups_destinations_by_url_and_user():
    cfg = AppConfig(sources=[
        SourceConfig("A", TransportKind.UDP, destinations=[dest("x", "https://rt.sentinel.mx/witsml", "svc"),
                                                           dest("y", "https://rt.sentinel.mx/witsml", "svc"),
                                                           dest("p")]),
        SourceConfig("B", TransportKind.UDP, destinations=[dest("z", "https://rt.sentinel.mx/witsml", "otro")])])
    assert link_servers(cfg) == 3
    assert [(s.name, s.user) for s in cfg.servers] == [("rt.sentinel.mx", "svc"), ("rt.sentinel.mx (2)", "otro")]
    a, b = cfg.sources
    assert [d.server for d in a.destinations] == ["rt.sentinel.mx", "rt.sentinel.mx", ""]
    assert b.destinations[0].server == "rt.sentinel.mx (2)"
    assert link_servers(cfg) == 0  # ya enlazados


def test_server_validation_and_secret_key():
    assert ServerConfig("rt", "http://x", "u").errors()
    assert ServerConfig("", "https://x", "u").errors()
    s = ServerConfig("rt", "https://rt/witsml", "svc")
    assert s.errors() == [] and s.secret_key == dest("x", "https://rt/witsml", "svc").secret_key


def test_effective_channels_priority_and_cleanup():
    src = SourceConfig("A", TransportKind.UDP, channels=["ROPA", "HKLA", "BORRADA"])
    assert effective_channels(src, dest("x"), PROFILE) == ["ROPA", "HKLA"]
    assert effective_channels(src, dest("x", channels=["HKLA"]), PROFILE) == ["HKLA"]
    assert effective_channels(SourceConfig("B", TransportKind.UDP), dest("x"), PROFILE) == ["ROPA", "WOBA", "HKLA"]
    assert effective_channels(src, dest("x", channels=["NADA"]), PROFILE) == []


def test_round_trip_keeps_servers_and_channels(tmp_path):
    store = ConfigStore(tmp_path / "c.json")
    cfg = AppConfig(sources=[SourceConfig("A", TransportKind.UDP, channels=["ROPA"],
                                          destinations=[dest("x", "https://rt/witsml", "svc")])])
    link_servers(cfg)
    store.save(cfg)
    back = store.load()
    assert back.servers[0].name == "rt" and back.sources[0].channels == ["ROPA"]
    assert back.sources[0].destinations[0].server == "rt"


def test_old_config_without_servers_is_linked_on_load(tmp_path):
    store = ConfigStore(tmp_path / "c.json")
    store.save(AppConfig(sources=[SourceConfig("A", TransportKind.UDP,
                                               destinations=[dest("x", "https://rt/witsml", "svc")])]))
    assert store.load().servers[0].url == "https://rt/witsml"
