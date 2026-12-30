from typing import List, Optional, Dict, Any
from features.witsml_transmission.domain.models import AuditSoapRecord
from features.witsml_transmission.ports.witsml_repository import WitsmlConfigRepositoryPort, WitsmlAuditRepositoryPort


class SqliteWitsmlRepository(WitsmlConfigRepositoryPort, WitsmlAuditRepositoryPort):
    """Adaptador de persistencia SQLite para entornos y auditoría WITSML."""

    def __init__(self, db_manager):
        self.db = db_manager

    def get_all_profiles(self) -> List[Dict[str, Any]]:
        return self.db.get_witsml_configs()

    def get_profile_by_id(self, profile_id: int) -> Optional[Dict[str, Any]]:
        configs = self.db.get_witsml_configs()
        try:
            target_id = int(profile_id)
        except (ValueError, TypeError):
            return None
        return next((c for c in configs if c.get('id') == target_id), None)

    def save_profile(self, data: Dict[str, Any], profile_id: Optional[int] = None) -> int:
        target_id = profile_id or data.get('id')
        if target_id:
            self.db.update_witsml_config(target_id, data)
            return target_id
        return self.db.add_witsml_config(data)

    def delete_profile(self, profile_id: int) -> None:
        if hasattr(self.db, 'delete_witsml_config'):
            self.db.delete_witsml_config(profile_id)

    # Alias de compatibilidad
    def get_all(self) -> List[Dict[str, Any]]:
        return self.get_all_profiles()

    def get_by_id(self, profile_id: int) -> Optional[Dict[str, Any]]:
        return self.get_profile_by_id(profile_id)

    def save(self, data: Any, profile_id: Optional[int] = None) -> int:
        if isinstance(data, dict):
            return self.save_profile(data, profile_id)
        payload = getattr(data, 'settings_payload', {})
        payload['name'] = getattr(data, 'name', '')
        return self.save_profile(payload, getattr(data, 'id', None))

    def delete(self, profile_id: int) -> None:
        self.delete_profile(profile_id)

    def log_event(self, event: AuditSoapRecord) -> None:
        self.db.log_audit_event(
            event.connection_id, event.target_server, event.operation,
            event.result_code, event.latency_ms, event.summary_msg,
            event.request_xml, event.response_xml
        )

    def get_last_events(
        self,
        connection_id: Any,
        target_server: Optional[str] = None,
        limit: int = 50,
    ) -> List[Dict[str, Any]]:
        """
        Compatibilidad con la vista de auditoría, que solo conoce el target.

        Si no se recibe ``target_server``, el primer argumento se interpreta
        como el target y se consultan todas las conexiones.
        """
        if target_server is None:
            return self.db.get_audit_events_by_target(str(connection_id), limit)
        return self.db.get_last_audit_events(int(connection_id), target_server)

    def clear_events(
        self, connection_id: Any, target_server: Optional[str] = None
    ) -> None:
        if target_server is None:
            self.db.clear_audit_events_by_target(str(connection_id))
        else:
            self.db.clear_audit_events(int(connection_id), target_server)