"""
Puerta de licencias del cliente. Preparada para la fase SLA (se integra al final).

Cada función que pertenece a un módulo pregunta `gate.allows(Module.X)`. Mientras no
haya SLA, la puerta por omisión (`AllowAllGate`) lo permite todo. Los identificadores
coinciden con los del ecosistema Sentinel (propuesta técnica, inventario de licencias).
"""
from enum import Enum
from typing import Iterable, Protocol


class Module(str, Enum):
    CORE = "core"
    SERIAL = "serial"
    MULTI_SERVER = "multi_server"
    TRAJECTORY = "trajectory"
    REPORTING = "reporting"
    UOM_CONVERSION = "uom_conversion"
    ADVANCED_ROUTING = "advanced_routing"


MODULE_LABELS = {
    Module.CORE: "Núcleo WITS0 y envío",
    Module.SERIAL: "Ingesta serie RS-232/USB",
    Module.MULTI_SERVER: "Transmisión a varios servidores",
    Module.TRAJECTORY: "Trayectorias",
    Module.REPORTING: "Exportación de auditoría",
    Module.UOM_CONVERSION: "Conversión de unidades",
    Module.ADVANCED_ROUTING: "Re-enrutamiento físico (códigos de otro canal y sensores compartidos)",
}


class LicenseGate(Protocol):
    def allows(self, module: Module) -> bool: ...


class AllowAllGate:
    """Puerta por omisión hasta integrar el SLA."""

    def allows(self, module: Module) -> bool:
        return True


class FixedGate:
    """Puerta con un conjunto fijo de módulos (pruebas y, después, el resultado del SLA)."""

    def __init__(self, allowed: Iterable[Module]) -> None:
        self._allowed = frozenset(allowed)

    def allows(self, module: Module) -> bool:
        return module in self._allowed


class LicenseDenied(PermissionError):
    def __init__(self, module: Module) -> None:
        self.module = module
        super().__init__(f"Requiere el módulo «{MODULE_LABELS[module]}».")


def requirement_hint(module: Module) -> str:
    """Texto de tooltip para un control deshabilitado por licencia."""
    return f"Requiere el módulo «{MODULE_LABELS[module]}» en la licencia."
