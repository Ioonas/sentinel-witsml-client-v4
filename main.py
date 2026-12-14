"""Punto de entrada y composición raíz de Sentinel WITSML Client v4."""
import sys

from PySide6.QtWidgets import QApplication

from features.witsml_transmission.adapters.httpx_wmls_client import HttpxWmlsClient
from features.witsml_transmission.presentation.witsml_controller import WitsmlController
from features.witsml_transmission.presentation.witsml_panel import WitsmlPanel
from shared.app_metadata import APP_APPLICATION_ID, APP_NAME, APP_VERSION
from ui.main_window import MainWindow, placeholder
from ui.styles.theme import stylesheet


def build_window() -> MainWindow:
    controller = WitsmlController(lambda url, user, pwd: HttpxWmlsClient(url, user, pwd))
    sections = [
        ("Servidor WMLS", WitsmlPanel(controller)),
        ("Fuentes WITS0", placeholder("Fuentes WITS0", "Recepción WITS 0 por serie y red. Próxima fase.")),
        ("Mapeo de canales", placeholder("Mapeo de canales", "Asignación de canales WITS 0 a curvas de log. Próxima fase.")),
        ("Auditoría", placeholder("Auditoría", "Registro local de operaciones enviadas al servidor. Próxima fase.")),
        ("Configuración", placeholder("Configuración", "Preferencias de la aplicación. Próxima fase.")),
    ]
    window = MainWindow(sections)
    window._controller = controller  # mantiene vivo el controlador
    return window


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setDesktopFileName(APP_APPLICATION_ID)
    app.setStyle("Fusion")
    app.setStyleSheet(stylesheet())
    window = build_window()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
