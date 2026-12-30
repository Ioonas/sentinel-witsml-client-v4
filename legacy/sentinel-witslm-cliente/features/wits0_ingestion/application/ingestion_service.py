"""
features/wits0_ingestion/application/ingestion_service.py
Servicio de aplicación para coordinar la ingesta WITS0, ciclo de vida de conexiones y simulación.
"""
from typing import Optional, List, Dict, Any, Set, Tuple

from features.wits0_ingestion.domain.models import ConnectionConfig, TransportType
from features.wits0_ingestion.domain.parser import Wits0Parser
from features.wits0_ingestion.ports.connection_repository import ConnectionRepositoryPort
from features.wits0_ingestion.ports.ingestion_listener import IngestionListenerPort
from shared.licensing.domain.models import SystemModule

try:
    from features.wits0_ingestion.ports.transport_port import Wits0TransportPort as TransportPort
except (ImportError, AttributeError):
    try:
        from features.wits0_ingestion.ports.transport_port import TransportPort
    except (ImportError, AttributeError):
        TransportPort = Any  # type: ignore


class IngestionService:
    """Caso de uso de orquestación de conexiones WITS0 y despacho de tramas."""

    def __init__(
        self,
        repository: ConnectionRepositoryPort,
        transport: Optional[TransportPort] = None,
        license_service=None,
    ):
        self.repository = repository
        self.repo = repository  # Alias de compatibilidad
        self.transport = transport
        # La integración de licenciamiento se conserva como dependencia
        # opcional para que el composition root pueda inyectarla sin acoplar
        # todavía la lógica de ingesta a un esquema de licencias concreto.
        self.license_service = license_service
        self.raw_stream_buffers: Dict[int, str] = {}
        self.active_listeners: Dict[int, IngestionListenerPort] = {}
        self._simulated_conns: Dict[int, bool] = {}
        self._active_connections: Set[int] = set()

    @staticmethod
    def _is_serial_config(config: ConnectionConfig) -> bool:
        transport_type = getattr(config, "transport_type", None)
        return transport_type == TransportType.SERIAL or str(transport_type) == TransportType.SERIAL.value

    def _serial_license_active(self) -> bool:
        if self.license_service is None:
            return True
        return self.license_service.is_module_active(SystemModule.SERIAL.value)

    @staticmethod
    def _serial_license_message() -> str:
        return (
            "El módulo 'serial' no está activo en la licencia. "
            "La ingesta RS-232/USB requiere una licencia que incluya 'serial'."
        )

    # -------------------------------------------------------------------------
    # Métodos de Acceso y Persistencia
    # -------------------------------------------------------------------------
    def get_connections(self) -> List[ConnectionConfig]:
        """Obtiene la lista de todas las configuraciones de conexión registradas."""
        return self.repository.get_all()

    def get_all_connections(self) -> List[ConnectionConfig]:
        """Alias para get_connections."""
        return self.get_connections()

    def get_connection(self, conn_id: int) -> Optional[ConnectionConfig]:
        """Obtiene una conexión por su identificador único."""
        return self.repository.get_by_id(conn_id)

    def get_connection_by_id(self, conn_id: int) -> Optional[ConnectionConfig]:
        """Alias para get_connection."""
        return self.get_connection(conn_id)

    def save_connection(self, config: ConnectionConfig) -> int:
        """Persiste una conexión nueva o actualizada."""
        return self.repository.save(config)

    def delete_connection(self, conn_id: int) -> None:
        """Elimina una conexión y detiene su escucha si estuviera activa."""
        self.stop_connection(conn_id)
        self.repository.delete(conn_id)

    # -------------------------------------------------------------------------
    # Control de Estado y Transmisión
    # -------------------------------------------------------------------------
    def is_running(self, conn_id: int) -> bool:
        """Verifica si una conexión se encuentra en estado de escucha activa."""
        if self.transport:
            if hasattr(self.transport, "is_running"):
                return self.transport.is_running(conn_id) or self._simulated_conns.get(conn_id, False)
            if hasattr(self.transport, "is_connected"):
                return self.transport.is_connected(conn_id) or self._simulated_conns.get(conn_id, False)
        return conn_id in self._active_connections or self._simulated_conns.get(conn_id, False)

    def test_connection(self, config: ConnectionConfig) -> Tuple[bool, str]:
        """Prueba el recurso físico sin iniciar la escucha continua."""
        if self._is_serial_config(config) and not self._serial_license_active():
            return False, self._serial_license_message()
        if self.transport and hasattr(self.transport, "test_connection"):
            return self.transport.test_connection(config)
        return False, "El adaptador de transporte no soporta prueba de enlace."

    def is_connection_active(self, conn_id: int) -> bool:
        """Alias para is_running."""
        return self.is_running(conn_id)

    def start_connection(
        self,
        conn_id: int,
        listener: Optional[IngestionListenerPort] = None,
        config_override: Optional[ConnectionConfig] = None
    ) -> bool:
        """Inicia el transporte de red o serial para la conexión indicada."""
        config = config_override or self.repository.get_by_id(conn_id)
        if not config:
            if listener:
                listener.on_log_emitted(conn_id, "ERROR", f"Configuración ID #{conn_id} no encontrada.")
            return False

        if self._is_serial_config(config) and not self._serial_license_active():
            if self.is_running(conn_id):
                self.stop_connection(conn_id, listener)
            if hasattr(self.repository, "update_status"):
                self.repository.update_status(conn_id, "Licencia requerida", is_active=False)
            if listener:
                listener.on_status_changed(conn_id, "🔒 Licencia requerida", "#e74c3c")
                listener.on_log_emitted(conn_id, "ERROR", self._serial_license_message())
            return False

        if self.is_running(conn_id):
            if listener:
                listener.on_log_emitted(conn_id, "INFO", f"El enlace [{config.name}] ya está en ejecución.")
            return True

        if listener:
            self.active_listeners[conn_id] = listener
        self.raw_stream_buffers[conn_id] = ""

        if listener:
            listener.on_status_changed(conn_id, "🟡 Conectando...", "#f39c12")
            listener.on_log_emitted(conn_id, "INFO", f"Iniciando enlace [{config.name}] ({config.transport_type.value})")

        ok = False
        if self.transport and hasattr(self.transport, "start_connection"):
            # API vigente: el adaptador publica tramas y estados en este servicio,
            # que actúa como IngestionListenerPort y los reenvía a la UI.
            ok = self.transport.start_connection(config, self)
        elif self.transport and hasattr(self.transport, "start_listening"):
            # Compatibilidad con adaptadores/mocks de la API anterior.
            try:
                ok = self.transport.start_listening(
                    config,
                    self._on_chunk_received,
                    self._on_transport_status
                )
            except TypeError:
                ok = self.transport.start_listening(config, listener)
        else:
            if listener:
                listener.on_log_emitted(
                    conn_id,
                    "ERROR",
                    "No hay adaptador de transporte configurado para abrir el enlace.",
                )
            ok = False

        if ok:
            self._active_connections.add(conn_id)
            if hasattr(self.repository, "update_status"):
                # El enlace aún puede fallar al abrir el puerto/socket dentro del
                # worker. No se declara "Conectado" hasta recibir el estado real.
                self.repository.update_status(conn_id, "Conectando", is_active=False)
            if listener:
                listener.on_status_changed(conn_id, "🟡 Enlace iniciado", "#D19A36")
                listener.on_log_emitted(
                    conn_id,
                    "INFO",
                    f"Solicitud de enlace [{config.name}] iniciada; esperando confirmación del transporte.",
                )
        else:
            if hasattr(self.repository, "update_status"):
                self.repository.update_status(conn_id, "Error de enlace", is_active=False)
            if listener:
                listener.on_status_changed(conn_id, "🔴 Error Enlace", "#e74c3c")
                listener.on_log_emitted(conn_id, "ERROR", f"Fallo al conectar enlace [{config.name}].")

        return ok

    def stop_connection(
        self,
        conn_id: int,
        listener: Optional[IngestionListenerPort] = None
    ) -> None:
        """Detiene la escucha del transporte para la conexión especificada."""
        self._simulated_conns.pop(conn_id, None)
        self._active_connections.discard(conn_id)

        if self.transport and hasattr(self.transport, "stop_connection"):
            self.transport.stop_connection(conn_id)
        elif self.transport and hasattr(self.transport, "stop_listening"):
            self.transport.stop_listening(conn_id)
        elif self.transport and hasattr(self.transport, "stop"):
            self.transport.stop()

        effective_listener = listener or self.active_listeners.pop(conn_id, None)
        self.raw_stream_buffers.pop(conn_id, None)

        if hasattr(self.repository, "update_status"):
            self.repository.update_status(conn_id, "Desconectado", is_active=False)

        if effective_listener:
            effective_listener.on_status_changed(conn_id, "⚪ Detenido", "#8b949e")
            effective_listener.on_log_emitted(conn_id, "INFO", f"Enlace #{conn_id} detenido y recursos liberados.")

    # -------------------------------------------------------------------------
    # Inyección Simulada de Datos
    # -------------------------------------------------------------------------
    def inject_simulated_frame(
        self,
        conn_id: int,
        raw_frame: str,
        listener: Optional[IngestionListenerPort] = None
    ) -> None:
        """Inyecta una trama de prueba, activa el estado de conexión y distribuye la telemetría."""
        effective_listener = listener or self.active_listeners.get(conn_id)
        if not effective_listener:
            return

        self.active_listeners[conn_id] = effective_listener
        was_running = self.is_running(conn_id)
        self._simulated_conns[conn_id] = True

        if not was_running:
            effective_listener.on_status_changed(conn_id, "🟢 En Línea", "#2ecc71")
            effective_listener.on_log_emitted(
                conn_id, "INFO", f"Simulación iniciada: enlace #{conn_id} activado en modo prueba."
            )

        parsed = Wits0Parser.parse_packet(raw_frame)
        effective_listener.on_raw_frame_received(conn_id, raw_frame)

        if parsed:
            effective_listener.on_data_parsed(conn_id, parsed)
            claves = ", ".join(list(parsed.keys())[:5])
            effective_listener.on_log_emitted(
                conn_id,
                "SUCCESS",
                f"Trama de prueba: {len(parsed)} ítems decodificados ({claves}…)."
            )
        else:
            effective_listener.on_log_emitted(
                conn_id,
                "WARN",
                "Trama de prueba inyectada sin ítems WITS0 decodificables."
            )

    # -------------------------------------------------------------------------
    # Callbacks del StreamingTransportAdapter
    # -------------------------------------------------------------------------
    def _on_chunk_received(self, conn_id: int, chunk_bytes: bytes) -> None:
        """Acumula fragmentos del socket y extrae tramas completas &&...!!."""
        listener = self.active_listeners.get(conn_id)
        if not listener:
            return

        try:
            text = chunk_bytes.decode('ascii', errors='ignore')
        except Exception:
            return

        self.raw_stream_buffers[conn_id] = self.raw_stream_buffers.get(conn_id, "") + text
        buffer = self.raw_stream_buffers[conn_id]

        while "&&" in buffer and "!!" in buffer:
            start_idx = buffer.find("&&")
            end_idx = buffer.find("!!", start_idx)
            if end_idx == -1:
                break

            full_frame = buffer[start_idx:end_idx + 2]
            buffer = buffer[end_idx + 2:]
            self.raw_stream_buffers[conn_id] = buffer

            listener.on_raw_frame_received(conn_id, full_frame)
            parsed_data = Wits0Parser.parse_packet(full_frame)
            if parsed_data:
                listener.on_data_parsed(conn_id, parsed_data)

    def _on_transport_status(self, conn_id: int, status_text: str, color_hex: str) -> None:
        """Propaga los cambios de estado del socket físico hacia el listener/UI."""
        listener = self.active_listeners.get(conn_id)
        if listener:
            listener.on_status_changed(conn_id, status_text, color_hex)

    # -------------------------------------------------------------------------
    # Implementación de IngestionListenerPort para el adaptador de transporte
    # -------------------------------------------------------------------------
    def on_raw_frame_received(self, conn_id: int, raw_frame: str) -> None:
        """Reenvía la trama completa a la UI y publica su decodificación WITS0."""
        listener = self.active_listeners.get(conn_id)
        if not listener:
            return

        listener.on_raw_frame_received(conn_id, raw_frame)
        parsed_data = Wits0Parser.parse_packet(raw_frame)
        if parsed_data:
            listener.on_data_parsed(conn_id, parsed_data)

    def on_data_parsed(self, conn_id: int, data: Dict[str, str]) -> None:
        listener = self.active_listeners.get(conn_id)
        if listener:
            listener.on_data_parsed(conn_id, data)

    def on_status_changed(self, conn_id: int, status_text: str, color_hex: str) -> None:
        """
        Sincroniza el estado persistido con el estado real del transporte y lo
        reenvía a la UI. El worker es la única fuente de verdad para "Conectado".
        """
        upper = str(status_text or "").upper()
        negative = any(tag in upper for tag in (
            "DESCONECT", "RECONECT", "REINTENT", "FALLO", "ERROR", "DETENID", "STOPPED"
        ))
        active = (not negative) and any(tag in upper for tag in (
            "CONECTADO", "ESCUCHANDO", "EN LÍNEA", "EN LINEA", "STREAM"
        ))
        pending = any(tag in upper for tag in (
            "CONECTANDO", "ABRIENDO", "INICIADO", "ESPERANDO", "DETENIENDO"
        ))

        if active:
            self._active_connections.add(conn_id)
            if hasattr(self.repository, "update_status"):
                self.repository.update_status(conn_id, "Conectado", is_active=True)
        elif negative or pending:
            self._active_connections.discard(conn_id)
            if hasattr(self.repository, "update_status"):
                persisted = "Conectando" if pending and not negative else "Desconectado"
                self.repository.update_status(conn_id, persisted, is_active=False)

        self._on_transport_status(conn_id, status_text, color_hex)

    def on_log_emitted(self, conn_id: int, level: str, message: str) -> None:
        listener = self.active_listeners.get(conn_id)
        if listener:
            listener.on_log_emitted(conn_id, level, message)

    # -------------------------------------------------------------------------
    # Utilidades para Puertos Seriales
    # -------------------------------------------------------------------------
    def get_available_com_ports(self) -> List[Tuple[str, str]]:
        if self.transport and hasattr(self.transport, "get_available_com_ports"):
            return self.transport.get_available_com_ports()
        return [("COM1", "Puerto Serial Estándar COM1")]

    def autonegotiate_serial(self, port_name: str) -> Tuple[bool, dict]:
        if not self._serial_license_active():
            return False, {"error": self._serial_license_message()}
        if self.transport and hasattr(self.transport, "autonegotiate_serial"):
            return self.transport.autonegotiate_serial(port_name)
        return True, {"baudrate": 9600, "parity": "N"}