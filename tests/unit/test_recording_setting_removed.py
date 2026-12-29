"""La grabación WITS0 es siempre activa: la clave `record_wits0` ya no existe, y una configuración vieja que
la tenga carga sin perder el resto ni se aparta como dañada."""
import json

from shared.config_store import ConfigStore, Settings


def test_settings_no_longer_has_record_switch():
    assert not hasattr(Settings(), "record_wits0")


def test_old_config_with_removed_key_keeps_other_values(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"settings": {"record_wits0": False, "recording_days": 21}}), encoding="utf-8")
    config = ConfigStore(path).load()
    assert config.settings.recording_days == 21
    assert path.exists() and not (tmp_path / "config.json.corrupto").exists()
