from abc import ABC, abstractmethod
from typing import List, Optional
from features.wits0_ingestion.domain.models import ConnectionConfig


class ConnectionRepositoryPort(ABC):
    @abstractmethod
    def get_all(self) -> List[ConnectionConfig]:
        """Obtiene todas las configuraciones de conexión registradas."""
        pass

    @abstractmethod
    def get_by_id(self, conn_id: int) -> Optional[ConnectionConfig]:
        """Obtiene una configuración específica por ID."""
        pass

    @abstractmethod
    def save(self, config: ConnectionConfig) -> int:
        """Guarda o actualiza una configuración y devuelve su ID asignado."""
        pass

    @abstractmethod
    def delete(self, conn_id: int) -> bool:
        """Elimina una configuración por ID."""
        pass