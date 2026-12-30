from typing import Protocol, List, Dict, Any, Tuple


class MappingFileStoragePort(Protocol):
    """Puerto SPI para importación y exportación de mapeos en JSON/CSV."""

    def export_mappings(self, file_path: str, tab_name: str, channels: List[Dict[str, Any]]) -> bool:
        """Exporta una lista de canales a un archivo JSON o CSV."""
        ...

    def import_mappings(self, file_path: str) -> Tuple[bool, str, Dict[str, Any]]:
        """Importa y valida canales desde un archivo JSON o CSV."""
        ...