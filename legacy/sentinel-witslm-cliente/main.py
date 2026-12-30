"""
main.py
Punto de entrada oficial de Sentinel WITSML Client.
Composition Root: Orquesta e inyecta la infraestructura hexagonal hacia la ventana principal.
"""
import os
import sys
import ctypes
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QIcon

from config.database import DatabaseManager

# 0. Licenciamiento Criptográfico Offline y Modo Desarrollo
from shared.licensing import LicenseService

# 1. Ingesta WITS0 (Dominio -> Puertos -> Adaptadores -> Aplicación)
from features.wits0_ingestion import (
    IngestionService,
    SqliteConnectionRepository,
    QtBridgeAdapter,
    StreamingTransportAdapter
)

# 2. Mapeo de Canales (Dominio -> Puertos -> Adaptadores -> Aplicación)
from features.channel_mapping import (
    MappingService,
    SqliteMappingRepository,
    FileMappingStorageAdapter
)

# 3. Transmisión WITSML HTTP/2 y Soporte de Trayectorias
from features.witsml_transmission import (
    TransmissionService,
    HttpxTransportAdapter,
    SqliteWitsmlRepository,
    TrajectoryService,
    TrajectoryFileReader,
)

from shared.app_metadata import (
    APP_APPLICATION_ID, APP_NAME, APP_VERSION
)
from ui.main_window import MainWindow
from ui.splash_screen import SplashScreen

try:
    from ui.styles.theme_manager import ThemeManager
except ImportError:
    ThemeManager = None

try:
    from ui.styles.density import DensityManager
except ImportError:
    DensityManager = None


def main():
    if os.name == 'nt':
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            APP_APPLICATION_ID
        )

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)

    base_dir = os.path.dirname(os.path.abspath(__file__))
    icon_path = os.path.join(base_dir, 'assets', 'icon.png')
    if os.path.exists(icon_path):
        app.setWindowIcon(QIcon(icon_path))

    # La densidad se resuelve antes del QSS para que la primera pintura ya
    # use las métricas correctas en pantallas compactas.
    if DensityManager is not None:
        DensityManager.apply_for_screen(app)

    if ThemeManager and hasattr(ThemeManager, 'setup_theme'):
        ThemeManager.setup_theme(app)

    # -------------------------------------------------------------------------
    # 0. Licenciamiento (Soporta SENTINEL_DEV_MODE=1 para bypass de laboratorio)
    # -------------------------------------------------------------------------
    license_service = LicenseService.for_development()

    # -------------------------------------------------------------------------
    # 1. Infraestructura de Persistencia Relacional SQLite
    # -------------------------------------------------------------------------
    db_manager = DatabaseManager()

    # -------------------------------------------------------------------------
    # 2. Funcionalidad 1: WITS0 Ingestion (Con pyserial y gobernanza de licencia)
    # -------------------------------------------------------------------------
    conn_repo = SqliteConnectionRepository(db_manager)
    streaming_transport = StreamingTransportAdapter()
    ingestion_service = IngestionService(conn_repo, streaming_transport, license_service=license_service)
    bridge_manager = QtBridgeAdapter(ingestion_service, db_manager)

    # -------------------------------------------------------------------------
    # 3. Funcionalidad 2: Mapeo de Canales (SPI Repositorio + SPI Archivos)
    # -------------------------------------------------------------------------
    map_repo = SqliteMappingRepository(db_manager)
    file_storage = FileMappingStorageAdapter()
    mapping_service = MappingService(map_repo, file_storage, license_service=license_service)

    # -------------------------------------------------------------------------
    # 4. Funcionalidad 3: Transmisión WITSML (HTTP/2 + SOAP + Trayectorias)
    # -------------------------------------------------------------------------
    witsml_repo = SqliteWitsmlRepository(db_manager)
    witsml_transport = HttpxTransportAdapter()
    transmission_service = TransmissionService(
        witsml_transport, witsml_repo, license_service=license_service
    )
    trajectory_service = TrajectoryService(
        TrajectoryFileReader(),
        transmission_service,
        license_service=license_service,
    )

    # -------------------------------------------------------------------------
    # 5. Ventana Principal (Adaptadores Primarios Desacoplados de BD)
    # -------------------------------------------------------------------------
    window = MainWindow(
        bridge_manager=bridge_manager,
        mapping_service=mapping_service,
        transmission_service=transmission_service,
        witsml_config_repo=witsml_repo,
        witsml_audit_repo=witsml_repo,
        license_service=license_service,
        trajectory_service=trajectory_service,
    )

    splash = SplashScreen(duration_ms=3000)
    screen_geo = app.primaryScreen().geometry()
    x = (screen_geo.width() - splash.width()) // 2
    y = (screen_geo.height() - splash.height()) // 2
    splash.move(x, y)

    def launch_app():
        window.show()

    splash.animation_finished.connect(launch_app)
    splash.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()