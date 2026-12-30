from typing import List, Optional

from features.wits0_ingestion.application.connection_factory import build_connection_config
from features.wits0_ingestion.domain.models import ConnectionConfig
from features.wits0_ingestion.ports.connection_repository import ConnectionRepositoryPort


class SqliteConnectionRepository(ConnectionRepositoryPort):
    """Adaptador de persistencia SQLite para configuraciones de conexiones WITS0."""

    def __init__(self, db_manager):
        self.db = db_manager

    def get_all(self) -> List[ConnectionConfig]:
        raw_rows = self.db.get_connections()
        return [self._to_domain(r) for r in raw_rows]

    def get_by_id(self, conn_id: int) -> Optional[ConnectionConfig]:
        r = self.db.get_connection(conn_id)
        return self._to_domain(r) if r else None

    def save(self, config: ConnectionConfig) -> int:
        data = {
            'name': config.name,
            'type': config.transport_type.value,
            'host': config.host,
            'port': config.port,
            'bind_host': config.bind_host,
            'serial_port': config.serial_port,
            'baudrate': config.baudrate,
            'parity': config.parity,
            'bytesize': config.bytesize,
            'stopbits': config.stopbits,
            'is_active': 1 if config.is_active else 0
        }
        if config.id:
            self.db.update_connection(config.id, data)
            return config.id
        return self.db.add_connection(data)

    def delete(self, conn_id: int) -> None:
        self.db.delete_connection(conn_id)

    def update_status(self, conn_id: int, status: str, is_active: bool) -> None:
        self.db.update_connection_status(conn_id, status, is_active)

    @staticmethod
    def _to_domain(row: dict) -> ConnectionConfig:
        return build_connection_config(row)
