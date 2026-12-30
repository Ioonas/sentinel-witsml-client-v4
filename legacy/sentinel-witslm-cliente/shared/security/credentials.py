"""
shared/security/credentials.py
Cifrado de credenciales en reposo para el cliente de escritorio.

En Windows se usa DPAPI (CryptProtectData/CryptUnprotectData) a través de
ctypes. DPAPI liga el secreto al usuario y a la máquina, sin obligar al
operador a administrar una llave adicional. El formato almacenado incluye un
prefijo versionado para poder migrar en el futuro sin ambigüedad.
"""
from __future__ import annotations

import base64
import ctypes
import logging
import os
from ctypes import wintypes
from typing import Optional

logger = logging.getLogger("Sentinel-Witsml.Credentials")

_DPAPI_PREFIX = "dpapi:v1:"
_CRYPTPROTECT_UI_FORBIDDEN = 0x1
_ENTROPY = b"Sentinel-WITSML-Client/Credentials/v1"

_crypt32 = None
_kernel32 = None


class CredentialStorageError(RuntimeError):
    """No fue posible cifrar o descifrar una credencial local."""


class _DataBlob(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_char)),
    ]


def _make_blob(data: bytes):
    """Crea un DATA_BLOB y conserva el buffer para que no sea recolectado."""
    if not data:
        return _DataBlob(0, None), None
    buffer = (ctypes.c_char * len(data)).from_buffer_copy(data)
    blob = _DataBlob(
        len(data),
        ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)),
    )
    return blob, buffer


def _load_dpapi():
    global _crypt32, _kernel32
    if _crypt32 is not None and _kernel32 is not None:
        return _crypt32, _kernel32

    if os.name != "nt" or not hasattr(ctypes, "WinDLL"):
        raise CredentialStorageError(
            "DPAPI solo está disponible en Windows; no se puede cifrar la credencial."
        )

    try:
        crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

        crypt32.CryptProtectData.argtypes = [
            ctypes.POINTER(_DataBlob),
            wintypes.LPCWSTR,
            ctypes.POINTER(_DataBlob),
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(_DataBlob),
        ]
        crypt32.CryptProtectData.restype = wintypes.BOOL

        crypt32.CryptUnprotectData.argtypes = [
            ctypes.POINTER(_DataBlob),
            ctypes.POINTER(wintypes.LPWSTR),
            ctypes.POINTER(_DataBlob),
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(_DataBlob),
        ]
        crypt32.CryptUnprotectData.restype = wintypes.BOOL

        kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        kernel32.LocalFree.restype = ctypes.c_void_p
    except (OSError, AttributeError) as exc:
        raise CredentialStorageError(
            f"No se pudo inicializar DPAPI: {exc}"
        ) from exc

    _crypt32 = crypt32
    _kernel32 = kernel32
    return _crypt32, _kernel32


def is_dpapi_available() -> bool:
    """Indica si el runtime actual puede usar DPAPI."""
    try:
        _load_dpapi()
        return True
    except CredentialStorageError:
        return False


def is_protected_secret(value: Optional[str]) -> bool:
    """True si el valor ya tiene el formato cifrado de Sentinel."""
    return str(value or "").startswith(_DPAPI_PREFIX)


def _dpapi_protect(plain_bytes: bytes) -> bytes:
    crypt32, kernel32 = _load_dpapi()
    in_blob, in_buffer = _make_blob(plain_bytes)
    entropy_blob, entropy_buffer = _make_blob(_ENTROPY)
    out_blob = _DataBlob()

    ok = crypt32.CryptProtectData(
        ctypes.byref(in_blob),
        "Sentinel WITSML credential",
        ctypes.byref(entropy_blob),
        None,
        None,
        _CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(out_blob),
    )
    # Los buffers deben permanecer vivos hasta que la API retorne.
    _ = (in_buffer, entropy_buffer)
    if not ok:
        raise ctypes.WinError(ctypes.get_last_error())

    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        if out_blob.pbData:
            kernel32.LocalFree(ctypes.cast(out_blob.pbData, ctypes.c_void_p))


def _dpapi_unprotect(cipher_bytes: bytes) -> bytes:
    crypt32, kernel32 = _load_dpapi()
    in_blob, in_buffer = _make_blob(cipher_bytes)
    entropy_blob, entropy_buffer = _make_blob(_ENTROPY)
    out_blob = _DataBlob()

    ok = crypt32.CryptUnprotectData(
        ctypes.byref(in_blob),
        None,
        ctypes.byref(entropy_blob),
        None,
        None,
        _CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(out_blob),
    )
    _ = (in_buffer, entropy_buffer)
    if not ok:
        raise ctypes.WinError(ctypes.get_last_error())

    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        if out_blob.pbData:
            kernel32.LocalFree(ctypes.cast(out_blob.pbData, ctypes.c_void_p))


def protect_secret(value: Optional[str]) -> str:
    """
    Cifra una credencial para almacenarla en SQLite.

    Un valor vacío se conserva vacío. Un valor ya cifrado se devuelve sin
    cambios para que las operaciones de guardado sean idempotentes.
    """
    text = "" if value is None else str(value)
    if not text:
        return ""
    if is_protected_secret(text):
        return text

    try:
        cipher = _dpapi_protect(text.encode("utf-8"))
    except Exception as exc:
        raise CredentialStorageError(
            "No se pudo cifrar la contraseña con DPAPI."
        ) from exc

    return _DPAPI_PREFIX + base64.b64encode(cipher).decode("ascii")


def unprotect_secret(value: Optional[str]) -> str:
    """
    Descifra una credencial almacenada.

    Los valores sin prefijo se consideran texto heredado y se devuelven tal
    cual para permitir la migración de bases existentes. Un valor cifrado que
    no pueda descifrarse falla de forma cerrada con CredentialStorageError.
    """
    text = "" if value is None else str(value)
    if not text:
        return ""
    if not is_protected_secret(text):
        return text

    encoded = text[len(_DPAPI_PREFIX):]
    try:
        cipher = base64.b64decode(encoded, validate=True)
        plain = _dpapi_unprotect(cipher)
        return plain.decode("utf-8")
    except Exception as exc:
        raise CredentialStorageError(
            "No se pudo descifrar la contraseña almacenada con DPAPI."
        ) from exc
