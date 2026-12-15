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
