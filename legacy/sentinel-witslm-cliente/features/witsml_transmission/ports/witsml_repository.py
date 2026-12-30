from typing import Protocol, List, Optional, Dict, Any
from features.witsml_transmission.domain.models import AuditSoapRecord


class WitsmlConfigRepositoryPort(Protocol):
    """Puerto SPI para persistencia de perfiles y entornos de transmisión WITSML."""

    def get_all_profiles(self) -> List[Dict[str, Any]]:
        """Obtiene la lista de entornos de trabajo guardados."""
        ...

    def get_profile_by_id(self, profile_id: int) -> Optional[Dict[str, Any]]:
        """Obtiene un entorno de trabajo específico por identificador."""
        ...

    def save_profile(self, data: Dict[str, Any], profile_id: Optional[int] = None) -> int:
        """Guarda o actualiza un entorno de trabajo."""
        ...


class WitsmlAuditRepositoryPort(Protocol):
    """Puerto SPI para auditoría y registro circular de transacciones SOAP."""

    def log_event(self, event: AuditSoapRecord) -> None:
        """Registra un evento de transacción manteniendo el límite de retención circular."""
        ...

    def get_last_events(self, connection_id: int, target_server: str) -> List[Dict[str, Any]]:
        """Obtiene los últimos 50 eventos registrados para un servidor."""
        ...

    def clear_events(self, connection_id: int, target_server: str) -> None:
        """Limpia los eventos registrados de un servidor."""
        ...