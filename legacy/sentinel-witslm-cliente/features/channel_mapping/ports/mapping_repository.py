from typing import Protocol, List, Optional
from features.channel_mapping.domain.models import ChannelMapping


class MappingRepositoryPort(Protocol):
    """Puerto SPI para la persistencia de mapeos y pestañas por conexión."""

    def get_mappings(self, connection_id: int, tab_name: Optional[str] = None) -> List[ChannelMapping]:
        ...

    def save_mapping(self, mapping: ChannelMapping) -> int:
        ...

    def replace_tab_mappings(
        self,
        connection_id: int,
        tab_name: str,
        mappings: List[ChannelMapping]
    ) -> None:
        """Reemplaza todos los mapeos de una pestaña dentro de una transacción."""
        ...

    def delete_mappings_by_tab(self, connection_id: int, tab_name: str) -> None:
        ...

    def get_connection_tabs(self, connection_id: int) -> List[str]:
        ...

    def save_connection_tabs(self, connection_id: int, tab_names: List[str]) -> None:
        ...

    def delete_connection_tab(self, connection_id: int, tab_name: str) -> None:
        ...

    def rename_connection_tab(self, connection_id: int, old_name: str, new_name: str) -> bool:
        """Renombra atómicamente la pestaña y todos sus canales mapeados."""
        ...