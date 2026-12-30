"""
features/witsml_transmission/application/trajectory_service.py
Caso de uso de importación, consulta y despacho del objeto WITSML trajectory.
"""
from __future__ import annotations

from dataclasses import replace
from typing import Optional, Tuple

from features.witsml_transmission.application.transmission_service import (
    TransmissionService,
)
from features.witsml_transmission.domain.models import (
    ServerTargetConfig,
    TrajectoryDataBatch,
    TrajectoryImportResult,
    TransmissionResult,
)
from features.witsml_transmission.domain.soap_builder import get_schema_details
from features.witsml_transmission.domain.trajectory_validation import (
    validate_batch_context,
)
from features.witsml_transmission.ports.trajectory_reader import TrajectoryReaderPort
from shared.licensing.domain.models import LicenseAccessDeniedError, SystemModule


class TrajectoryService:
    """Orquesta el lector local y el transporte WITSML para trayectorias."""

    def __init__(
        self,
        reader: TrajectoryReaderPort,
        transmission_service: TransmissionService,
        license_service=None,
    ):
        self.reader = reader
        self.transmission_service = transmission_service
        self.license_service = license_service

    def _ensure_available(self) -> None:
        if self.license_service is None:
            return
        if not self.license_service.is_module_active(SystemModule.TRAJECTORY.value):
            raise LicenseAccessDeniedError(
                module_name=SystemModule.TRAJECTORY.value,
                message=(
                    "La importación, consulta y envío de trayectorias requiere "
                    "el módulo 'trajectory' activo en su licencia."
                ),
            )

    def is_available(self) -> bool:
        if self.license_service is None:
            return True
        return bool(self.license_service.is_module_active(SystemModule.TRAJECTORY.value))

    def import_file(
        self,
        file_path: str,
    ) -> Tuple[bool, str, Optional[TrajectoryImportResult]]:
        """Lee un XLSX/XLSM/XML y devuelve estaciones normalizadas a métrico."""
        try:
            self._ensure_available()
        except LicenseAccessDeniedError as exc:
            return False, str(exc), None
        return self.reader.read(file_path)

    def prepare_batch(
        self,
        batch: TrajectoryDataBatch,
        target: ServerTargetConfig,
        uid_well: str = "",
        uid_wellbore: str = "",
        uid_trajectory: str = "",
        name_well: str = "",
        name_wellbore: str = "",
        name_trajectory: str = "",
    ) -> TrajectoryDataBatch:
        """Alinea el contexto del objeto con el servidor y la versión WITSML destino."""
        _, schema_version = get_schema_details(target.server_type)
        final_well = (uid_well or batch.uid_well or target.uid_well).strip()
        final_wellbore = (
            uid_wellbore or batch.uid_wellbore or target.uid_wellbore
        ).strip()
        final_trajectory = (
            uid_trajectory or batch.uid_trajectory or target.uid_trajectory
        ).strip()
        return replace(
            batch,
            uid_well=final_well,
            name_well=(name_well or batch.name_well or target.name_well or final_well).strip(),
            uid_wellbore=final_wellbore,
            name_wellbore=(
                name_wellbore
                or batch.name_wellbore
                or target.name_wellbore
                or final_wellbore
            ).strip(),
            uid_trajectory=final_trajectory,
            name_trajectory=(
                name_trajectory
                or batch.name_trajectory
                or target.name_trajectory
                or final_trajectory
            ).strip(),
            schema_version=schema_version,
        )

    def validate_for_send(
        self,
        batch: TrajectoryDataBatch,
    ) -> Tuple[bool, list[str]]:
        return validate_batch_context(batch)

    def send(
        self,
        target: ServerTargetConfig,
        batch: TrajectoryDataBatch,
        connection_id: Optional[int] = None,
    ) -> Tuple[bool, str, Optional[TransmissionResult]]:
        """Valida el contexto y despacha la trayectoria al servidor."""
        try:
            self._ensure_available()
        except LicenseAccessDeniedError as exc:
            return False, str(exc), None

        valid, errors = self.validate_for_send(batch)
        if not valid:
            return False, "La trayectoria no está lista para envío:\n" + "\n".join(errors), None

        result = self.transmission_service.dispatch_trajectory(
            target, batch, connection_id=connection_id
        )
        return result.success, result.summary_message, result

    def fetch_trajectories(
        self,
        target: ServerTargetConfig,
        uid_well: str,
        uid_wellbore: str,
    ):
        """Lista las trayectorias existentes de una rama."""
        try:
            self._ensure_available()
        except LicenseAccessDeniedError as exc:
            return False, str(exc), []
        return self.transmission_service.fetch_trajectories(
            target, uid_well, uid_wellbore
        )

    def fetch_trajectory(
        self,
        target: ServerTargetConfig,
        uid_well: str,
        uid_wellbore: str,
        uid_trajectory: str,
    ):
        """Recupera una trayectoria completa para previsualizarla o reenviarla."""
        try:
            self._ensure_available()
        except LicenseAccessDeniedError as exc:
            return False, str(exc), None
        return self.transmission_service.fetch_trajectory(
            target, uid_well, uid_wellbore, uid_trajectory
        )
