"""
shared/licensing/__init__.py
Módulo de licenciamiento criptográfico Ed25519 y control de acceso por capacidades.
"""
from shared.licensing.domain.models import (
    SystemModule, LicenseStatus, LicenseCertificate,
    LicenseAccessDeniedError, MODULE_LABELS, create_dev_mode_certificate
)
from shared.licensing.domain.verifier import (
    serialize_canonical_payload, evaluate_lease_status, parse_and_verify_certificate
)
from shared.licensing.application.license_service import LicenseService
from shared.licensing.application.guard import require_module

__all__ = [
    "SystemModule",
    "LicenseStatus",
    "LicenseCertificate",
    "LicenseAccessDeniedError",
    "MODULE_LABELS",
    "create_dev_mode_certificate",
    "LicenseService",
    "require_module",
    "serialize_canonical_payload",
    "evaluate_lease_status",
    "parse_and_verify_certificate"
]