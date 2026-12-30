"""
shared/app_metadata.py
Fuente única de verdad para la identidad y los metadatos de ejecución del cliente.
"""
from __future__ import annotations

import os
import platform
import sys
from pathlib import Path
from typing import Dict


APP_NAME = "Sentinel WITSML Client"
APP_VERSION = "3.4.0"
APP_VERSION_LABEL = f"v{APP_VERSION}"
APP_ORGANIZATION = "Sentinel"
APP_APPLICATION_ID = "sentinel.witsml.client.3.4"


def get_runtime_metadata() -> Dict[str, str]:
    """Devuelve datos de versión y plataforma sin depender de la capa visual."""
    try:
        from PySide6 import __version__ as pyside_version
    except Exception:
        pyside_version = "No disponible"

    try:
        from PySide6.QtCore import qVersion
        qt_version = qVersion()
    except Exception:
        qt_version = "No disponible"

    install_dir = (
        Path(sys.executable).resolve().parent
        if getattr(sys, "frozen", False)
        else Path(__file__).resolve().parents[1]
    )
    return {
        "application": APP_NAME,
        "version": APP_VERSION,
        "version_label": APP_VERSION_LABEL,
        "python": platform.python_version(),
        "pyside6": pyside_version,
        "qt": qt_version,
        "os": platform.platform(),
        "architecture": platform.machine() or "No disponible",
        "executable": sys.executable or "No disponible",
        "install_dir": str(install_dir),
        "process_mode": "Empaquetado" if getattr(sys, "frozen", False) else "Código fuente",
        "working_dir": os.getcwd(),
    }
