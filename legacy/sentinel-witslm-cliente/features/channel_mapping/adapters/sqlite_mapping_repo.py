from typing import List, Optional
from features.channel_mapping.domain.models import ChannelMapping
from features.channel_mapping.ports.mapping_repository import MappingRepositoryPort


class SqliteMappingRepository(MappingRepositoryPort):
    """Adaptador de persistencia SQLite para mapeos de canales."""

    def __init__(self, db_manager):
        self.db = db_manager

    def get_mappings(self, connection_id: int, tab_name: Optional[str] = None) -> List[ChannelMapping]:
        rows = self.db.get_mappings(connection_id, tab_name)
        return [self._to_domain(r) for r in rows]

    @staticmethod
    def _to_db_dict(mapping: ChannelMapping) -> dict:
        return {
            'connection_id': mapping.connection_id,
            'tab_name': mapping.tab_name,
            'raw_mnemonic': mapping.raw_mnemonic,
            'source_raw_mnemonic': mapping.source_raw_mnemonic,
            'witsml_channel': mapping.witsml_channel,
            'uom': mapping.uom,
            'description': mapping.description,
            'offset': float(mapping.offset or 0.0),
            'is_index': mapping.is_index,
            'depth_index': mapping.depth_index,
            'time_index': mapping.time_index,
            'enabled': mapping.enabled
        }

    def save_mapping(self, mapping: ChannelMapping) -> None:
        self.db.save_mapping(self._to_db_dict(mapping))

    def replace_tab_mappings(
        self,
        connection_id: int,
        tab_name: str,
        mappings: List[ChannelMapping]
    ) -> None:
        payload = [self._to_db_dict(m) for m in mappings]
        if hasattr(self.db, "replace_mappings_for_tab"):
            self.db.replace_mappings_for_tab(connection_id, tab_name, payload)
            return

        # Fallback para gestores de BD sin transacción dedicada.
        self.db.delete_mappings_by_tab(connection_id, tab_name)
        for item in payload:
            self.db.save_mapping(item)

    def delete_mappings_by_tab(self, connection_id: int, tab_name: str) -> None:
        self.db.delete_mappings_by_tab(connection_id, tab_name)

    def get_connection_tabs(self, connection_id: int) -> List[str]:
        return self.db.get_connection_tabs(connection_id)

    def save_connection_tabs(self, connection_id: int, tab_names: List[str]) -> None:
        self.db.save_connection_tabs(connection_id, tab_names)

    def rename_connection_tab(self, connection_id: int, old_name: str, new_name: str) -> bool:
        if hasattr(self.db, 'rename_connection_tab'):
            return self.db.rename_connection_tab(connection_id, old_name, new_name)
        return False

    def delete_connection_tab(self, connection_id: int, tab_name: str) -> None:
        self.db.delete_connection_tab(connection_id, tab_name)

    @staticmethod
    def _to_domain(row: dict) -> ChannelMapping:
        return ChannelMapping(
            id=row.get('id'),
            connection_id=row['connection_id'],
            tab_name=row.get('tab_name', 'General'),
            raw_mnemonic=row['raw_mnemonic'],
            source_raw_mnemonic=row.get('source_raw_mnemonic'),
            witsml_channel=row.get('witsml_channel', ''),
            uom=row.get('uom', 'unitless'),
            description=row.get('description', ''),
            offset=float(row.get('offset', 0.0) or 0.0),
            is_index=int(row.get('is_index', 0)),
            depth_index=row.get('depth_index', 'Not Present'),
            time_index=row.get('time_index', 'Not Present'),
            enabled=int(row.get('enabled', 1))
        )