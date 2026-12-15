"""Punto de entrada y composición raíz de Sentinel WITSML Client v4."""
import sys

from pathlib import Path

from PySide6.QtCore import QStandardPaths
from PySide6.QtWidgets import QApplication

from features.channel_mapping.presentation.mapping_panel import MappingPanel
from features.wits0_ingestion.presentation.controller import Wits0Controller
from features.wits0_ingestion.presentation.sources_panel import SourcesPanel
from features.witsml_transmission.adapters.httpx_wmls_client import HttpxWmlsClient
from features.witsml_transmission.presentation.witsml_controller import WitsmlController
from features.witsml_transmission.presentation.witsml_panel import WitsmlPanel
from shared.app_metadata import APP_APPLICATION_ID, APP_NAME, APP_VERSION
from shared.config_store import ConfigStore
from ui.main_window import MainWindow, placeholder
from ui.styles.theme import stylesheet


def config_path() -> Path:
    base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
    return Path(base or Path.home() / ".sentinel-witsml-client") / "config.json"


def build_window() -> MainWindow:
    controller = WitsmlController(lambda url, user, pwd: HttpxWmlsClient(url, user, pwd))
    wits0 = Wits0Controller(ConfigStore(config_path()), controller)
    sections = [
        ("Servidor WMLS", WitsmlPanel(controller)),
        ("Fuentes WITS0", SourcesPanel(wits0)),
        ("Mapeo de canales", MappingPanel(wits0)),
        ("Auditoría", placeholder("Auditoría", "Registro local de operaciones enviadas al servidor. Próxima fase.")),
        ("Configuración", placeholder("Configuración", "Preferencias de la aplicación. Próxima fase.")),
    ]
    window = MainWindow(sections)
    window._controller = controller  # mantiene vivos los controladores
    window._wits0 = wits0
    return window


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setDesktopFileName(APP_APPLICATION_ID)
    app.setStyle("Fusion")
    app.setStyleSheet(stylesheet())
    window = build_window()
    app.aboutToQuit.connect(window._wits0.stop_all)  # cierra sockets y envía lo pendiente
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
