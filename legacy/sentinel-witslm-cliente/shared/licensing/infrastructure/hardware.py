"""
shared/licensing/infrastructure/hardware.py
Adaptador de infraestructura para gestión persistente del identificador de instalación (UUIDv4)
y cálculo de huellas de hardware flexibles.
"""
import os
import uuid
import hashlib
import platform
from typing import Optional


def _get_default_storage_dir() -> str:
    if os.name == 'nt':
        app_data = os.environ.get('APPDATA') or os.path.expanduser('~')
        base_dir = os.path.join(app_data, 'SentinelWitsmlClient')
    else:
        base_dir = os.path.expanduser('~/.sentinel_witsml')
    os.makedirs(base_dir, exist_ok=True)
    return base_dir


def get_default_storage_path() -> str:
    return os.path.join(_get_default_storage_dir(), 'installation.key')


def get_default_license_path() -> str:
    """Ruta persistente de la licencia activa, independiente del directorio de trabajo."""
    return os.path.join(_get_default_storage_dir(), 'license.lic')


def get_or_create_installation_id(storage_file: Optional[str] = None) -> str:
    key_path = storage_file or get_default_storage_path()
    if os.path.exists(key_path):
        try:
            with open(key_path, 'r', encoding='utf-8') as f:
                saved_id = f.read().strip()
                if saved_id:
                    uuid.UUID(saved_id)
                    return saved_id
        except Exception:
            pass

    new_id = str(uuid.uuid4())
    try:
        with open(key_path, 'w', encoding='utf-8') as f:
            f.write(new_id)
    except Exception:
        pass
    return new_id


def get_flexible_hardware_fingerprint() -> str:
    raw_components = [
        platform.machine(),
        platform.processor(),
        platform.system()
    ]
    raw_str = ";".join(str(c).strip() for c in raw_components if c)
    return hashlib.sha256(raw_str.encode('utf-8')).hexdigest()[:16]