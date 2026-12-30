from typing import Dict, Any, Optional, List, Tuple
from dataclasses import replace
from PySide6.QtCore import QObject, Signal
from features.wits0_ingestion.application.connection_factory import build_connection_config
from features.wits0_ingestion.application.ingestion_service import IngestionService


class QtBridgeAdapter(QObject):
    """
    Driving Adapter: satisface IngestionListenerPort y traduce los eventos
    de dominio en señales PySide6 para la UI.
    """
    raw_frame_received_signal = Signal(int, str)
    data_received_signal = Signal(int, dict)
    status_changed_signal = Signal(int, str, str)
    log_emitted_signal = Signal(int, str, str)
    log_signal = Signal(str)
    connections_updated_signal = Signal()

    def __init__(self, service: IngestionService, db_manager=None):
        super().__init__()
        self.service = service
        self.db = db_manager

    # Implementación estructural de IngestionListenerPort
    def on_raw_frame_received(self, conn_id: int, raw_frame: str) -> None:
        self.raw_frame_received_signal.emit(conn_id, raw_frame)

    def on_data_parsed(self, conn_id: int, data: Dict[str, str]) -> None:
        self.data_received_signal.emit(conn_id, data)

    def on_status_changed(self, conn_id: int, status_text: str, color_hex: str) -> None:
        self.status_changed_signal.emit(conn_id, status_text, color_hex)

    def on_log_emitted(self, conn_id: int, level: str, message: str) -> None:
        self.log_emitted_signal.emit(conn_id, level, message)
        self.log_signal.emit(f"[{level}] (ID {conn_id}) {message}")

    # Operaciones delegadas al servicio
    def start_connection(self, conn_id: int, config: Optional[dict] = None) -> bool:
        override = build_connection_config(config) if config else None
        if override is not None and override.id is None:
            override = replace(override, id=conn_id)
        return self.service.start_connection(conn_id, self, config_override=override)

    def stop_connection(self, conn_id: int) -> None:
        self.service.stop_connection(conn_id, self)
    
    def is_running(self, conn_id: int) -> bool:
        return self.service.is_running(conn_id)

    def test_connection(self, conn_id: Optional[int] = None, data: Optional[Dict[str, Any]] = None) -> Tuple[bool, str]:
        """Prueba el enlace con los datos actuales del formulario o con la conexión guardada."""
        config = build_connection_config(data) if data else None
        if config is None and conn_id is not None:
            config = self.service.get_connection(conn_id)
        if config is None:
            return False, "No hay una configuración de conexión para probar."
        return self.service.test_connection(config)

    def inject_simulated_frame(self, conn_id: int, raw_frame: str) -> None:
        self.service.inject_simulated_frame(conn_id, raw_frame, self)

    def get_all_connections(self) -> List[Dict[str, Any]]:
        configs = self.service.get_connections()
        return [
            {
                'id': c.id,
                'name': c.name,
                'type': c.transport_type.value,
                'host': c.host,
                'port': c.port,
                'bind_host': c.bind_host,
                'serial_port': c.serial_port,
                'baudrate': c.baudrate,
                'parity': c.parity,
                'bytesize': c.bytesize,
                'stopbits': c.stopbits,
                'is_active': 1 if c.is_active else 0
            }
            for c in configs
        ]