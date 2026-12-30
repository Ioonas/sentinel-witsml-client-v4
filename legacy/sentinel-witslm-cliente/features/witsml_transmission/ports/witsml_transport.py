from typing import Protocol, Tuple, Dict, Any, Optional
from features.witsml_transmission.domain.models import (
    ServerTargetConfig, LogDataBatch, TransmissionResult, TrajectoryDataBatch
)


class WitsmlTransportPort(Protocol):
    """Puerto SPI para comunicación SOAP sobre HTTP(S) hacia servidores WITSML."""

    def send_batch(self, target: ServerTargetConfig, batch: LogDataBatch) -> TransmissionResult:
        """Emite un lote de telemetría hacia un servidor específico."""
        ...

    def send_trajectory(
        self,
        target: ServerTargetConfig,
        batch: TrajectoryDataBatch,
    ) -> TransmissionResult:
        """Crea o actualiza un objeto trajectory completo en el servidor."""
        ...

    def get_capabilities(self, target: ServerTargetConfig) -> Tuple[bool, str, Dict[str, Any]]:
        """Consulta capacidades del servidor (WMLS_GetCap)."""
        ...

    def fetch_wells(self, target: ServerTargetConfig) -> Tuple[bool, str, list]:
        """Consulta los pozos disponibles en el servidor."""
        ...

    def fetch_wellbores(self, target: ServerTargetConfig, uid_well: str) -> Tuple[bool, str, list]:
        """Consulta las ramas asociadas al pozo especificado."""
        ...

    def fetch_trajectories(
        self,
        target: ServerTargetConfig,
        uid_well: str,
        uid_wellbore: str,
    ) -> Tuple[bool, str, list]:
        """Consulta las trayectorias asociadas a la rama especificada."""
        ...

    def fetch_trajectory(
        self,
        target: ServerTargetConfig,
        uid_well: str,
        uid_wellbore: str,
        uid_trajectory: str,
    ) -> Tuple[bool, str, Optional[TrajectoryDataBatch]]:
        """Recupera una trayectoria completa con sus estaciones."""
        ...