from features.channel_mapping.domain.mapping import ChannelMapping, MappingProfile, TimeSource
from features.wits0_ingestion.domain.sources import SourceConfig, TransportKind
from shared.config_store import AppConfig, ConfigStore


def test_round_trip(tmp_path):
    store = ConfigStore(tmp_path / "config.json")
    cfg = AppConfig(
        sources=[SourceConfig("Equipo", TransportKind.UDP, bind_host="0.0.0.0", port=1153)],
        profiles=[MappingProfile("Tiempo", "time", "0199", "TIME", "", [ChannelMapping("0113", "ROPA", "m/h", factor=2)],
                                 time_source=TimeSource.EPOCH_CODE)],
        server_url="https://www.witsml.sentinel.com.mx/witsml", server_user="svc")
    store.save(cfg)
    loaded = store.load()
    assert loaded == cfg
    text = (tmp_path / "config.json").read_text(encoding="utf-8")
    assert "password" not in text.lower() and "secreto" not in text.lower()


def test_missing_or_corrupt_file_gives_defaults(tmp_path):
    assert ConfigStore(tmp_path / "nope.json").load() == AppConfig()
    bad = tmp_path / "bad.json"
    bad.write_text("{no es json", encoding="utf-8")
    store = ConfigStore(bad)
    assert store.load() == AppConfig()
    assert (tmp_path / "bad.json.corrupto").exists()  # se conserva para revisarlo


def test_settings_round_trip_and_defaults(tmp_path):
    from shared.config_store import Settings
    store = ConfigStore(tmp_path / "c.json")
    cfg = AppConfig(settings=Settings(request_timeout_s=30, send_interval_ms=2000, reconnect_s=5, theme="light"))
    store.save(cfg)
    assert store.load().settings == cfg.settings
    assert AppConfig().settings == Settings(request_timeout_s=60, send_interval_ms=1000, reconnect_s=3, theme="dark")


def test_old_file_without_settings_loads_defaults(tmp_path):
    from shared.config_store import Settings
    path = tmp_path / "c.json"
    path.write_text('{"version": 1, "sources": [], "profiles": [], "server_url": "https://a", "server_user": "u"}',
                    encoding="utf-8")
    cfg = ConfigStore(path).load()
    assert cfg.server_url == "https://a" and cfg.settings == Settings()


def test_settings_validation():
    from shared.config_store import Settings
    assert Settings().errors() == []
    errors = " ".join(Settings(request_timeout_s=1, send_interval_ms=50, reconnect_s=0, theme="rosa").errors())
    assert "espera" in errors and "intervalo" in errors and "reconectar" in errors and "tema" in errors


def test_loading_migrates_old_factor_profiles(tmp_path):
    import json
    store = ConfigStore(tmp_path / "config.json")
    store.save(AppConfig(profiles=[MappingProfile("P", "depth", "0110", "DMEA", "m",
                                                  [ChannelMapping("0113", "ROPA", "m/h", factor=0.3048)])]))
    c = store.load().profiles[0].channels[0]
    assert (c.source_unit, c.factor) == ("ft/h", 1.0)
    assert "source_unit" in json.loads((tmp_path / "config.json").read_text(encoding="utf-8"))["profiles"][0]["channels"][0]
