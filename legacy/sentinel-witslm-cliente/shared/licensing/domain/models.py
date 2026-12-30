"""
shared/licensing/domain/models.py
Entidades de dominio puro y modelos inmutables para el sistema de licencias de Sentinel WITSML Client.
Independiente de PySide6, bases de datos o servicios de red.
"""
from dataclasses import dataclass
from enum import Enum
from typing import Tuple, Optional


class LicenseStatus(str, Enum):
    ACTIVE = "active"
    GRACE_PERIOD = "grace_period"
    EXPIRED = "expired"
    INVALID = "invalid"


class SystemModule(str, Enum):
    CORE = "core"
    SERIAL = "serial"
    MULTI_SERVER = "multi_server"
    TRAJECTORY = "trajectory"
    REPORTING = "reporting"
    UOM_CONVERSION = "uom_conversion"
    ADVANCED_ROUTING = "advanced_routing"


MODULE_LABELS = {
    SystemModule.CORE.value: "Núcleo WITS0 y Envío Primario",
    SystemModule.SERIAL.value: "Ingesta Serial RS-232 / USB",
    SystemModule.MULTI_SERVER.value: "Transmisión Multi-Servidor Paralela",
    SystemModule.TRAJECTORY.value: "Objeto Trajectory y Lector Excel",
    SystemModule.REPORTING.value: "Exportación y Auditoría SOAP",
    SystemModule.UOM_CONVERSION.value: "Conversión Dimensional Matemática",
    SystemModule.ADVANCED_ROUTING.value: "Re-enrutamiento Físico Dinámico",
}


class LicenseAccessDeniedError(PermissionError):
    """Excepción arrojada cuando un caso de uso requiere un módulo no licenciado."""
    def __init__(self, module_name: str, message: Optional[str] = None):
        self.module_name = module_name
        msg = message or f"Acceso restringido: el módulo '{module_name}' requiere una licencia activa."
        super().__init__(msg)


@dataclass(frozen=True)
class LicenseCertificate:
    """Entidad inmutable que representa la licencia digital firmada."""
    v: int
    kid: str
    lic_id: str
    customer: str
    product: str
    modules: Tuple[str, ...]
    installation_id: str
    issued_at: str
    lease_until: str
    offline_grace_days: int = 14
    signature_hex: str = ""

    def has_module(self, module_name: str) -> bool:
        clean = (
            module_name.value
            if isinstance(module_name, SystemModule)
            else str(module_name).strip().lower()
        )
        return any(str(m).strip().lower() == clean for m in self.modules)


def create_dev_mode_certificate(installation_id: str = "DEV-ENVIRONMENT") -> LicenseCertificate:
    """
    Genera un certificado virtual con la totalidad de los módulos habilitados
    para entornos de desarrollo, pruebas de laboratorio y depuración local.
    """
    all_modules = tuple(m.value for m in SystemModule)
    return LicenseCertificate(
        v=1,
        kid="dev-bypass-key",
        lic_id="LIC-DEV-BYPASS",
        customer="Laboratorio de Desarrollo Interno",
        product="sentinel-witsml-client",
        modules=all_modules,
        installation_id=installation_id,
        issued_at="2026-01-01T00:00:00Z",
        lease_until="2099-12-31T23:59:59Z",
        offline_grace_days=999,
        signature_hex="DEV_BYPASS_SIGNATURE"
    )