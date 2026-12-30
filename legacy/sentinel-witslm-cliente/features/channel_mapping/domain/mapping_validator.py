"""
features/channel_mapping/domain/mapping_validator.py
Motor de validación puro para el Asistente de Mapeo WITS0 -> WITSML.
Verifica unicidad, sintaxis y consistencia técnica según estándares Energistics.
"""
from dataclasses import dataclass
from enum import Enum
import re
from typing import Dict, List, Optional, Set

from shared.domain.uom import WITSML_UOMS, normalize_uom_alias


class ValidationSeverity(str, Enum):
    BLOCKING = "blocking"    # Impide aplicar cambios
    WARNING = "warning"      # Requiere confirmación/decisión del operador
    INFO = "info"            # Recomendación operativa


class IndexRole(str, Enum):
    NONE = "none"
    DEPTH = "depth"
    TIME = "time"


@dataclass(frozen=True)
class WizardChannelCandidate:
    """Representa la intención de mapeo de un canal antes de confirmarlo."""
    logical_code: str
    witsml_mnemonic: str
    source_raw_code: Optional[str] = None
    source_uom: str = ""
    configured_uom: str = ""
    description: str = ""
    index_role: IndexRole = IndexRole.NONE
    is_live: bool = False


@dataclass(frozen=True)
class ValidationFinding:
    """Resultado individual de auditoría de dominio."""
    severity: ValidationSeverity
    channel_code: str
    message: str
    suggested_action: Optional[str] = None


@dataclass(frozen=True)
class WizardValidationReport:
    """Reporte integral consolidado de validación."""
    findings: List[ValidationFinding]
    depth_assigned: bool
    time_assigned: bool

    @property
    def is_valid(self) -> bool:
        """Determina si la selección puede proceder (cero errores bloqueantes)."""
        return not any(f.severity == ValidationSeverity.BLOCKING for f in self.findings)

    @property
    def blocking_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == ValidationSeverity.BLOCKING)

    @property
    def warning_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == ValidationSeverity.WARNING)


def validate_mapping_candidates(
    candidates: List[WizardChannelCandidate],
    existing_tab_codes: Optional[Set[str]] = None,
    existing_tab_mnemonics: Optional[Set[str]] = None,
) -> WizardValidationReport:
    """
    Ejecuta la auditoría integral sobre la lista de canales candidatos.
    
    Reglas evaluadas:
    - Bloqueante: Códigos WITS0 lógicos duplicados o colisionando con la pestaña activa.
    - Bloqueante: Mnemónicos WITSML vacíos, repetidos o con caracteres inválidos.
    - Bloqueante: Múltiples curvas designadas con el rol de Tiempo Maestro.
    - Advertencia: UOM no registrada en el diccionario oficial Energistics.
    - Advertencia: Canales que comparten el mismo sensor físico de adquisición.
    - Advertencia: Ausencia de índices maestros (profundidad o tiempo).
    """
    findings: List[ValidationFinding] = []
    existing_codes = set(existing_tab_codes or [])
    existing_mnemonics = set(existing_tab_mnemonics or [])

    seen_codes: Set[str] = set()
    seen_mnemonics: Set[str] = set()
    source_usage: Dict[str, List[str]] = {}
    time_roles_count = 0
    depth_roles_count = 0

    mnemonic_regex = re.compile(r"^[a-zA-Z0-9_\-\.]{1,32}$")

    for c in candidates:
        code = c.logical_code.strip()
        mnem = c.witsml_mnemonic.strip()

        # 1. Validación de Código WITS0
        if not code:
            findings.append(ValidationFinding(
                severity=ValidationSeverity.BLOCKING,
                channel_code=code,
                message="El código WITS0 no puede estar vacío.",
                suggested_action="Asigne un identificador de 4 dígitos."
            ))
        elif code in seen_codes:
            findings.append(ValidationFinding(
                severity=ValidationSeverity.BLOCKING,
                channel_code=code,
                message=f"El código WITS0 '{code}' está duplicado en la selección.",
                suggested_action="Modifique el código lógico para evitar colisiones."
            ))
        elif code in existing_codes:
            findings.append(ValidationFinding(
                severity=ValidationSeverity.BLOCKING,
                channel_code=code,
                message=f"El código WITS0 '{code}' ya existe en la pestaña activa.",
                suggested_action="Omita el canal o edite su código de salida."
            ))
        seen_codes.add(code)

        # 2. Validación de Mnemónico WITSML
        if not mnem:
            findings.append(ValidationFinding(
                severity=ValidationSeverity.BLOCKING,
                channel_code=code,
                message=f"El mnemónico WITSML para el canal '{code}' está en blanco.",
                suggested_action="Defina un nombre de curva válido (ej. DMEA, ROPA)."
            ))
        else:
            if not mnemonic_regex.match(mnem):
                findings.append(ValidationFinding(
                    severity=ValidationSeverity.BLOCKING,
                    channel_code=code,
                    message=f"El mnemónico '{mnem}' contiene caracteres inválidos para esquemas XML.",
                    suggested_action="Utilice solo caracteres alfanuméricos, guiones o puntos."
                ))
            if mnem in seen_mnemonics:
                findings.append(ValidationFinding(
                    severity=ValidationSeverity.BLOCKING,
                    channel_code=code,
                    message=f"El mnemónico WITSML '{mnem}' está duplicado dentro de la selección.",
                    suggested_action="Asigne nombres de curva unívocos para el log WITSML."
                ))
            elif mnem in existing_mnemonics:
                findings.append(ValidationFinding(
                    severity=ValidationSeverity.BLOCKING,
                    channel_code=code,
                    message=f"El mnemónico '{mnem}' ya se encuentra configurado en la pestaña.",
                    suggested_action="Diferencie el mnemónico WITSML para evitar sobreescritura."
                ))
            seen_mnemonics.add(mnem)

        # 3. Validación de UOM (Tolerancia: Advertencia si es de campo / fuera de catálogo)
        target_uom = c.configured_uom.strip() or c.source_uom.strip()
        if target_uom:
            # normalize_uom_alias aplica minúsculas y alias (PSI, GPM, PPG, etc.).
            uom_canonical = normalize_uom_alias(target_uom)
            if uom_canonical != "unitless" and uom_canonical not in WITSML_UOMS:
                findings.append(ValidationFinding(
                    severity=ValidationSeverity.WARNING,
                    channel_code=code,
                    message=f"La unidad '{target_uom}' no está registrada en el diccionario oficial Energistics.",
                    suggested_action="Verifique la unidad operativa de campo o configure una conversión formal."
                ))

        # 4. Auditoría de Re-enrutamientos Compartidos
        raw_source = c.source_raw_code.strip() if c.source_raw_code else code
        source_usage.setdefault(raw_source, []).append(code)

        # 5. Roles de Índice
        if c.index_role == IndexRole.TIME:
            time_roles_count += 1
        elif c.index_role == IndexRole.DEPTH:
            depth_roles_count += 1

    # Detección de conflicto en índices de tiempo (Máximo 1 por selección)
    if time_roles_count > 1:
        findings.append(ValidationFinding(
            severity=ValidationSeverity.BLOCKING,
            channel_code="MULTIPLE_TIME_INDEX",
            message="Se ha asignado más de un canal como Índice de Tiempo Maestro.",
            suggested_action="Seleccione únicamente una curva como referencia temporal unívoca."
        ))

    # Un log WITSML tiene un único indexType: profundidad o tiempo, no ambos.
    if depth_roles_count > 0 and time_roles_count > 0:
        findings.append(ValidationFinding(
            severity=ValidationSeverity.BLOCKING,
            channel_code="MIXED_INDEX_TYPES",
            message="La selección contiene índice de profundidad y de tiempo a la vez.",
            suggested_action="Deje activo un solo tipo de índice maestro para el log WITSML."
        ))

    # Advertencias de sensores físicos compartidos
    for raw_src, assigned_codes in source_usage.items():
        if len(assigned_codes) > 1:
            findings.append(ValidationFinding(
                severity=ValidationSeverity.WARNING,
                channel_code=",".join(assigned_codes),
                message=f"La señal física '{raw_src}' alimenta a múltiples canales: {', '.join(assigned_codes)}.",
                suggested_action="Confirme que ambos canales derivan legítimamente del mismo sensor físico."
            ))

    # Advertencias por ausencia de índices maestros (No bloqueantes)
    if depth_roles_count == 0:
        findings.append(ValidationFinding(
            severity=ValidationSeverity.WARNING,
            channel_code="NO_DEPTH_INDEX",
            message="No se ha configurado ningún Índice de Profundidad Maestro en la selección.",
            suggested_action="Asigne una curva índice si transmitirá registros basados en profundidad."
        ))

    if time_roles_count == 0:
        findings.append(ValidationFinding(
            severity=ValidationSeverity.WARNING,
            channel_code="NO_TIME_INDEX",
            message="No se ha configurado ningún Índice de Tiempo Maestro en la selección.",
            suggested_action="Asigne una curva índice si transmitirá registros basados en tiempo."
        ))

    return WizardValidationReport(
        findings=findings,
        depth_assigned=(depth_roles_count > 0),
        time_assigned=(time_roles_count == 1)
    )