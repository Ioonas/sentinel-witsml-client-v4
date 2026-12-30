"""Puerto de lectura de archivos locales de trayectoria (XLSX / XML)."""
from typing import Optional, Protocol, Tuple

from features.witsml_transmission.domain.models import TrajectoryImportResult


class TrajectoryReaderPort(Protocol):
    """Contrato SPI para interpretar una trayectoria desde un archivo local."""

    def read(self, file_path: str) -> Tuple[bool, str, Optional[TrajectoryImportResult]]:
        """Lee, normaliza y valida un archivo de trayectoria."""
        ...
