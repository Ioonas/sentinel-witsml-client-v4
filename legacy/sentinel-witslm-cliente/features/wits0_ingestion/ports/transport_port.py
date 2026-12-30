from abc import ABC, abstractmethod

from features.wits0_ingestion.domain.models import ConnectionConfig
from features.wits0_ingestion.ports.ingestion_listener import IngestionListenerPort


class Wits0TransportPort(ABC):
    """Puerto de salida para transporte físico WITS0 (TCP, UDP o serial)."""

    @abstractmethod
    def start_connection(self, config: ConnectionConfig, listener: IngestionListenerPort) -> bool:
        """Inicia el socket o puerto serie y publica eventos en el listener."""
        pass

    @abstractmethod
    def stop_connection(self, conn_id: int) -> bool:
        """Detiene la conexión y libera sockets o descriptores de archivo COM."""
        pass

    @abstractmethod
    def is_running(self, conn_id: int) -> bool:
        """Indica si el transporte de la conexión especificada sigue activo."""
        pass
