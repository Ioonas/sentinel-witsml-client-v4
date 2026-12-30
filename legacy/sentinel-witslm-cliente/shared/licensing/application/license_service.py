"""
shared/licensing/application/license_service.py
Servicio de aplicación para inspección y control de acceso por módulos.
Soporta un bypass de ingeniería explícito mediante SENTINEL_DEV_MODE o
LicenseService.for_development(), además de carga y persistencia de licencias.
"""
import json
import os
from typing import Any, Dict, Optional, Tuple

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from shared.licensing.domain.models import (
    LicenseAccessDeniedError,
    LicenseCertificate,
    LicenseStatus,
    SystemModule,
    create_dev_mode_certificate,
)
from shared.licensing.domain.verifier import (
    evaluate_lease_status,
    parse_and_verify_certificate,
)
from shared.licensing.infrastructure.hardware import (
    get_default_license_path,
    get_or_create_installation_id,
)


_DEV_MODE_VALUES = {"1", "true", "yes", "on", "dev", "development", "local"}


class LicenseService:
    """Servicio de aplicación para inspección y control de acceso por módulos."""

    def __init__(
        self,
        public_key: Optional[Ed25519PublicKey] = None,
        installation_id: Optional[str] = None,
        dev_mode: Optional[bool] = None,
        public_key_hex: Optional[str] = None,
        license_path: Optional[str] = None,
        auto_load: bool = False,
    ):
        self._installation_id = installation_id or get_or_create_installation_id()
        self._public_key_error = ""
        self._public_key = self._resolve_public_key(public_key, public_key_hex)
        self._license_path = license_path or os.environ.get("SENTINEL_LICENSE_FILE") or None

        if dev_mode is None:
            env_val = os.environ.get("SENTINEL_DEV_MODE", "").strip().lower()
            self._dev_mode = env_val in _DEV_MODE_VALUES
        else:
            self._dev_mode = bool(dev_mode)

        if self._dev_mode:
            self._activate_development_mode()
        else:
            self._active_certificate = None
            self._status_message = "Modo Comunitario (Sin Licencia Comercial)"
            self._status = LicenseStatus.INVALID
            self._remaining_grace_days = 0

            if auto_load and self._license_path and os.path.exists(self._license_path):
                if self._public_key is None:
                    self._status_message = (
                        "Modo Comunitario: hay una licencia guardada, pero la clave "
                        "pública del emisor no está configurada."
                    )
                else:
                    ok, message = self.load_license_from_file(
                        self._license_path, persist=False
                    )
                    if not ok and not self._status_message.startswith("Modo Comunitario"):
                        self._status_message = f"Modo Comunitario: {message}"

    @classmethod
    def for_development(
        cls,
        installation_id: Optional[str] = None,
        license_path: Optional[str] = None,
    ) -> "LicenseService":
        """Crea un servicio con bypass total de licencia para desarrollo local."""
        return cls(
            installation_id=installation_id,
            dev_mode=True,
            license_path=license_path,
        )

    @classmethod
    def from_environment(
        cls,
        installation_id: Optional[str] = None,
        dev_mode: Optional[bool] = None,
        auto_load: bool = True,
        license_path: Optional[str] = None,
    ) -> "LicenseService":
        """
        Construye el servicio desde el entorno de ejecución.

        Variables soportadas:
        - SENTINEL_DEV_MODE=1
        - SENTINEL_LICENSE_PUBLIC_KEY=<hex Ed25519 de 32 bytes>
        - SENTINEL_LICENSE_PUBLIC_KEY_FILE=<ruta PEM o HEX>
        - SENTINEL_LICENSE_FILE=<ruta .lic alternativa>
        """
        resolved_path = (
            license_path
            or os.environ.get("SENTINEL_LICENSE_FILE")
            or get_default_license_path()
        )
        return cls(
            installation_id=installation_id,
            dev_mode=dev_mode,
            public_key_hex=os.environ.get("SENTINEL_LICENSE_PUBLIC_KEY"),
            license_path=resolved_path,
            auto_load=auto_load,
        )

    @property
    def is_dev_mode(self) -> bool:
        return self._dev_mode

    @property
    def active_certificate(self) -> Optional[LicenseCertificate]:
        return self._active_certificate

    @property
    def installation_id(self) -> str:
        return self._installation_id

    @property
    def license_path(self) -> Optional[str]:
        return self._license_path

    @property
    def public_key_configured(self) -> bool:
        return self._public_key is not None

    @property
    def public_key_error(self) -> str:
        return self._public_key_error

    @property
    def status_message(self) -> str:
        self._refresh_status()
        return self._status_message

    @property
    def status(self) -> LicenseStatus:
        return self._refresh_status()

    @property
    def remaining_grace_days(self) -> int:
        self._refresh_status()
        return self._remaining_grace_days

    @property
    def module_status(self) -> Dict[str, bool]:
        """Mapa de módulos conocidos y su estado actual, útil para la UI."""
        return {module.value: self.is_module_active(module) for module in SystemModule}

    def enable_development_bypass(self, reason: Optional[str] = None) -> "LicenseService":
        """Activa el bypass total en caliente. Uso exclusivo en desarrollo/pruebas."""
        self._dev_mode = True
        self._activate_development_mode(reason)
        return self

    def is_module_active(self, module_name: Any) -> bool:
        """Determina si un módulo está habilitado para su ejecución."""
        if self._dev_mode:
            return True

        module_value = self._module_value(module_name)
        if module_value == SystemModule.CORE.value:
            return True
        if not module_value:
            return False

        status = self._refresh_status()
        if status not in (LicenseStatus.ACTIVE, LicenseStatus.GRACE_PERIOD):
            return False
        return bool(
            self._active_certificate
            and self._active_certificate.has_module(module_value)
        )

    def require_module(self, module_name: Any, message: Optional[str] = None) -> None:
        """Lanza LicenseAccessDeniedError si el módulo solicitado no está activo."""
        if self.is_module_active(module_name):
            return
        module_value = self._module_value(module_name)
        raise LicenseAccessDeniedError(module_name=module_value, message=message)

    def load_license_from_dict(self, license_dict: Dict[str, Any]) -> Tuple[bool, str]:
        if not isinstance(license_dict, dict):
            return False, "El contenido de la licencia debe ser un objeto JSON."

        if self._dev_mode:
            self._activate_development_mode()
            return True, "Modo desarrollo activo: la licencia no es necesaria."

        if self._public_key is None:
            detail = self._public_key_error or "Clave pública del emisor no configurada."
            return False, detail

        ok, msg, cert, status, remaining = parse_and_verify_certificate(
            license_data=license_dict,
            public_key=self._public_key,
            expected_installation_id=self._installation_id,
        )

        if ok and cert:
            self._active_certificate = cert
            self._status = status
            self._remaining_grace_days = remaining
            self._status_message = msg
            return True, msg

        self._active_certificate = None
        self._status = status
        self._remaining_grace_days = 0
        self._status_message = f"Modo Comunitario: {msg}"
        return False, msg

    def load_license_from_file(
        self,
        file_path: str,
        persist: bool = True,
    ) -> Tuple[bool, str]:
        path = os.fspath(file_path)
        if not os.path.exists(path):
            return False, f"El archivo de licencia no existe: {path}"

        try:
            with open(path, "r", encoding="utf-8-sig") as handle:
                data = json.load(handle)
        except json.JSONDecodeError:
            return False, "El archivo contiene JSON malformado."
        except OSError as exc:
            return False, f"Error al leer la licencia: {exc}"
        except Exception as exc:
            return False, f"Error al leer la licencia: {exc}"

        if not isinstance(data, dict):
            return False, "El archivo de licencia debe contener un objeto JSON."

        ok, message = self.load_license_from_dict(data)
        if ok and persist and self._license_path:
            try:
                self._persist_license(data, path)
            except Exception as exc:
                message = (
                    f"{message} No se pudo guardar la licencia para el próximo "
                    f"inicio: {exc}"
                )
        return ok, message

    def clear_license(self, remove_persisted: bool = False) -> None:
        """Vuelve al modo comunitario y, opcionalmente, elimina la copia persistida."""
        if self._dev_mode:
            self._activate_development_mode()
            return

        self._active_certificate = None
        self._status = LicenseStatus.INVALID
        self._remaining_grace_days = 0
        self._status_message = "Modo Comunitario (Sin Licencia Comercial)"

        if remove_persisted and self._license_path and os.path.exists(self._license_path):
            try:
                os.remove(self._license_path)
            except OSError:
                pass

    def _activate_development_mode(self, reason: Optional[str] = None) -> None:
        self._active_certificate = create_dev_mode_certificate(self._installation_id)
        self._status = LicenseStatus.ACTIVE
        self._remaining_grace_days = 999
        self._status_message = reason or "MODO DESARROLLO ACTIVO (Bypass de Licencia)"

    def _refresh_status(self) -> LicenseStatus:
        if self._dev_mode:
            return self._status

        cert = self._active_certificate
        if cert is None:
            return self._status

        status, remaining = evaluate_lease_status(
            cert.lease_until,
            cert.offline_grace_days,
        )
        self._status = status
        self._remaining_grace_days = remaining

        if status == LicenseStatus.ACTIVE:
            self._status_message = f"Licencia activa ({cert.customer})"
        elif status == LicenseStatus.GRACE_PERIOD:
            self._status_message = (
                f"Licencia en período de gracia ({cert.customer}, "
                f"{remaining} días restantes)"
            )
        elif status == LicenseStatus.EXPIRED:
            self._status_message = (
                f"Licencia expirada el {cert.lease_until} "
                "(período de gracia agotado)"
            )
        else:
            self._status_message = "Licencia inválida: fecha de vigencia no reconocida"
        return self._status

    def _persist_license(self, data: Dict[str, Any], source_path: str) -> None:
        target_path = os.path.abspath(os.fspath(self._license_path))
        source_abs = os.path.abspath(os.fspath(source_path))
        if target_path == source_abs:
            return

        target_dir = os.path.dirname(target_path)
        if target_dir:
            os.makedirs(target_dir, exist_ok=True)
        temp_path = f"{target_path}.tmp"
        with open(temp_path, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
        os.replace(temp_path, target_path)

    def _resolve_public_key(
        self,
        public_key: Optional[Ed25519PublicKey],
        public_key_hex: Optional[str],
    ) -> Optional[Ed25519PublicKey]:
        if public_key is not None:
            if not isinstance(public_key, Ed25519PublicKey):
                self._public_key_error = "La clave pública proporcionada no es Ed25519."
                return None
            return public_key

        key_text = (public_key_hex or os.environ.get("SENTINEL_LICENSE_PUBLIC_KEY") or "").strip()
        if key_text:
            try:
                return self._parse_public_key_text(key_text)
            except Exception as exc:
                self._public_key_error = f"Clave pública Ed25519 inválida: {exc}"
                return None

        key_file = os.environ.get("SENTINEL_LICENSE_PUBLIC_KEY_FILE", "").strip()
        if key_file:
            try:
                with open(key_file, "rb") as handle:
                    key_bytes = handle.read()
                return self._parse_public_key_bytes(key_bytes)
            except Exception as exc:
                self._public_key_error = (
                    f"No se pudo cargar la clave pública desde '{key_file}': {exc}"
                )
                return None

        return None

    @staticmethod
    def _parse_public_key_text(key_text: str) -> Ed25519PublicKey:
        if "BEGIN PUBLIC KEY" in key_text:
            return LicenseService._parse_public_key_bytes(key_text.encode("utf-8"))
        clean_hex = (
            key_text.strip().lower().removeprefix("0x")
            .replace(" ", "").replace("\n", "").replace("\r", "")
        )
        return LicenseService._parse_public_key_bytes(bytes.fromhex(clean_hex))

    @staticmethod
    def _parse_public_key_bytes(key_bytes: bytes) -> Ed25519PublicKey:
        if b"BEGIN PUBLIC KEY" in key_bytes:
            loaded = serialization.load_pem_public_key(key_bytes)
            if not isinstance(loaded, Ed25519PublicKey):
                raise ValueError("la clave PEM no es Ed25519")
            return loaded

        try:
            text = key_bytes.decode("utf-8").strip()
        except UnicodeDecodeError:
            text = ""
        if text:
            clean_hex = text.lower().removeprefix("0x").replace(" ", "").replace("\n", "")
            key_bytes = bytes.fromhex(clean_hex)

        if len(key_bytes) != 32:
            raise ValueError("la clave pública debe tener 32 bytes (64 caracteres hex)")
        return Ed25519PublicKey.from_public_bytes(key_bytes)

    @staticmethod
    def _module_value(module_name: Any) -> str:
        if isinstance(module_name, SystemModule):
            return module_name.value
        return str(module_name).strip().lower()
