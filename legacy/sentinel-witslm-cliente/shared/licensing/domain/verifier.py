"""
shared/licensing/domain/verifier.py
Verificación asimétrica Ed25519, validación estricta del esquema de licencia
y evaluación de vigencia y períodos de gracia offline.
"""
import json
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, Tuple, Optional

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.exceptions import InvalidSignature

from shared.licensing.domain.models import (
    LicenseCertificate,
    LicenseStatus,
    SystemModule,
)


SUPPORTED_LICENSE_VERSION = 1
EXPECTED_PRODUCT = "sentinel-witsml-client"
REQUIRED_LICENSE_FIELDS = (
    "v",
    "kid",
    "lic_id",
    "customer",
    "product",
    "modules",
    "installation_id",
    "issued_at",
    "lease_until",
    "offline_grace_days",
    "signature_hex",
)
_KNOWN_MODULES = {module.value for module in SystemModule}


def serialize_canonical_payload(data: Dict[str, Any]) -> bytes:
    """
    Serialización canónica excluyendo la firma digital para comprobación Ed25519.

    El emisor debe firmar exactamente estos bytes: JSON compacto (sin espacios),
    claves ordenadas alfabéticamente y codificación UTF-8 con ``ensure_ascii=True``
    (comportamiento predeterminado de ``json.dumps``).
    """
    clean_data = {k: v for k, v in data.items() if k != "signature_hex"}
    return json.dumps(clean_data, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _parse_iso_utc(value: Any) -> Optional[datetime]:
    """Convierte una fecha ISO-8601 a datetime UTC, o None si es inválida."""
    if not isinstance(value, str) or not value.strip():
        return None

    text = value.strip()
    if text.endswith("Z"):
        text = f"{text[:-1]}+00:00"

    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None

    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _validate_license_schema(license_data: Dict[str, Any]) -> Optional[str]:
    """Valida tipos, campos obligatorios y valores conocidos del payload firmado."""
    if not isinstance(license_data, dict):
        return "El contenido de la licencia debe ser un objeto JSON."

    missing = [field for field in REQUIRED_LICENSE_FIELDS if field not in license_data]
    if missing:
        if "signature_hex" in missing:
            return "Firma digital ausente."
        return f"Campo obligatorio ausente en la licencia: {', '.join(missing)}."

    try:
        version = int(license_data.get("v"))
    except (TypeError, ValueError):
        return "La versión de licencia no es un número entero válido."

    if version != SUPPORTED_LICENSE_VERSION:
        return (
            f"Versión de licencia no soportada: {version}. "
            f"Se esperaba la versión {SUPPORTED_LICENSE_VERSION}."
        )

    for field in ("kid", "lic_id", "customer", "installation_id"):
        value = license_data.get(field)
        if not isinstance(value, str) or not value.strip():
            return f"El campo '{field}' debe ser una cadena no vacía."

    product = license_data.get("product")
    if not isinstance(product, str) or product.strip() != EXPECTED_PRODUCT:
        return f"La licencia no corresponde al producto '{EXPECTED_PRODUCT}'."

    modules_raw = license_data.get("modules")
    if not isinstance(modules_raw, (list, tuple)) or isinstance(modules_raw, str):
        return "El campo 'modules' debe ser una lista de módulos."
    if not modules_raw:
        return "La licencia no contiene módulos habilitados."

    modules = [str(module).strip().lower() for module in modules_raw]
    unknown_modules = sorted({module for module in modules if module not in _KNOWN_MODULES})
    if unknown_modules:
        return f"La licencia contiene módulos desconocidos: {', '.join(unknown_modules)}."

    if _parse_iso_utc(license_data.get("issued_at")) is None:
        return "El campo 'issued_at' no contiene una fecha ISO-8601 válida."

    if _parse_iso_utc(license_data.get("lease_until")) is None:
        return "El campo 'lease_until' no contiene una fecha ISO-8601 válida."

    grace_days = license_data.get("offline_grace_days")
    if isinstance(grace_days, bool):
        return "El campo 'offline_grace_days' debe ser un entero mayor o igual a cero."
    try:
        grace_int = int(grace_days)
    except (TypeError, ValueError):
        return "El campo 'offline_grace_days' debe ser un entero mayor o igual a cero."
    if grace_int < 0:
        return "El campo 'offline_grace_days' debe ser un entero mayor o igual a cero."

    signature_hex = license_data.get("signature_hex")
    if not isinstance(signature_hex, str) or not signature_hex.strip():
        return "Firma digital ausente."
    try:
        signature_bytes = bytes.fromhex(signature_hex.strip())
    except ValueError:
        return "La firma digital no está codificada en hexadecimal válido."
    if len(signature_bytes) != 64:
        return "La firma digital Ed25519 debe tener exactamente 64 bytes."

    return None


def evaluate_lease_status(
    lease_until_iso: str,
    grace_days: int,
    now_utc: Optional[datetime] = None,
) -> Tuple[LicenseStatus, int]:
    """Calcula el estado de vigencia y los días restantes de gracia."""
    ref_time = now_utc or datetime.now(timezone.utc)
    if ref_time.tzinfo is None:
        ref_time = ref_time.replace(tzinfo=timezone.utc)
    else:
        ref_time = ref_time.astimezone(timezone.utc)

    dt_lease = _parse_iso_utc(lease_until_iso)
    if dt_lease is None:
        return LicenseStatus.INVALID, 0

    try:
        grace_end = dt_lease + timedelta(days=int(grace_days))
    except (TypeError, ValueError, OverflowError):
        return LicenseStatus.INVALID, 0

    if ref_time <= dt_lease:
        return LicenseStatus.ACTIVE, 0
    if ref_time <= grace_end:
        remaining_days = max(0, (grace_end - ref_time).days)
        return LicenseStatus.GRACE_PERIOD, remaining_days
    return LicenseStatus.EXPIRED, 0


def parse_and_verify_certificate(
    license_data: Dict[str, Any],
    public_key: Ed25519PublicKey,
    expected_installation_id: Optional[str] = None,
    reference_utc: Optional[datetime] = None,
) -> Tuple[bool, str, Optional[LicenseCertificate], LicenseStatus, int]:
    """Valida esquema, firma Ed25519, producto, installation_id y vigencia."""
    schema_error = _validate_license_schema(license_data)
    if schema_error:
        return False, schema_error, None, LicenseStatus.INVALID, 0

    sig_hex = str(license_data.get("signature_hex", "")).strip()
    canonical_bytes = serialize_canonical_payload(license_data)
    try:
        public_key.verify(bytes.fromhex(sig_hex), canonical_bytes)
    except (InvalidSignature, ValueError, TypeError):
        return (
            False,
            "Fallo criptográfico: la firma digital no coincide o fue manipulada.",
            None,
            LicenseStatus.INVALID,
            0,
        )

    inst_id_cert = str(license_data.get("installation_id", "")).strip()
    if expected_installation_id and inst_id_cert != expected_installation_id.strip():
        return (
            False,
            "Discrepancia de equipo: la licencia está emitida para otra instalación.",
            None,
            LicenseStatus.INVALID,
            0,
        )

    lease_until = str(license_data.get("lease_until", "")).strip()
    grace_days = int(license_data.get("offline_grace_days", 14))
    status, remaining = evaluate_lease_status(lease_until, grace_days, reference_utc)

    if status == LicenseStatus.INVALID:
        return (
            False,
            f"Fecha de vigencia inválida en la licencia: {lease_until}.",
            None,
            status,
            0,
        )
    if status == LicenseStatus.EXPIRED:
        return (
            False,
            f"Licencia expirada el {lease_until} (período de gracia agotado).",
            None,
            status,
            0,
        )

    modules_raw = license_data.get("modules", [])
    modules_tuple = tuple(
        dict.fromkeys(str(module).strip().lower() for module in modules_raw)
    )

    cert = LicenseCertificate(
        v=int(license_data.get("v", 1)),
        kid=str(license_data.get("kid", "")).strip(),
        lic_id=str(license_data.get("lic_id", "")).strip(),
        customer=str(license_data.get("customer", "")).strip(),
        product=str(license_data.get("product", "")).strip(),
        modules=modules_tuple,
        installation_id=inst_id_cert,
        issued_at=str(license_data.get("issued_at", "")).strip(),
        lease_until=lease_until,
        offline_grace_days=grace_days,
        signature_hex=sig_hex,
    )

    if status == LicenseStatus.GRACE_PERIOD:
        message = (
            f"Licencia en período de gracia para {cert.customer} "
            f"({remaining} días restantes)."
        )
    else:
        message = f"Licencia válida para {cert.customer}."
    return True, message, cert, status, remaining
