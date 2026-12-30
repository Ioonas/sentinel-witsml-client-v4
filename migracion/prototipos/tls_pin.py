"""Prototipo de huella TLS fijada por servidor (Fase 3, migración del cliente viejo).

Diseño validado aquí:
1. Preflight: se conecta sin verificar, lee el certificado del servidor y calcula su SHA-256.
2. El operador confirma esa huella y se guarda junto al servidor.
3. Conexiones posteriores: el certificado fijado es el único ancla de confianza. Si el servidor
   presenta otro certificado, la verificación falla. Si el certificado cambia, se pide confirmar otra vez.

No depende de callbacks de verificación: la biblioteca estándar no los ofrece.
"""
import hashlib
import socket
import ssl
from typing import Optional


def fingerprint_der(der: bytes) -> str:
    """Huella SHA-256 en hexadecimal, en minúsculas, del certificado en formato DER."""
    return hashlib.sha256(der).hexdigest()


def fetch_peer_certificate(host: str, port: int, timeout: float = 5.0) -> bytes:
    """Lee el certificado que presenta el servidor, sin verificarlo (solo para preflight)."""
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    with socket.create_connection((host, port), timeout=timeout) as raw:
        with ctx.wrap_socket(raw, server_hostname=host) as tls:
            der = tls.getpeercert(binary_form=True)
    if not der:
        raise ssl.SSLError("el servidor no presentó certificado")
    return der


def pinned_context(pinned_pem: bytes) -> ssl.SSLContext:
    """Contexto que solo confía en el certificado fijado y exige nombre de host."""
    ctx = ssl.create_default_context(cadata=pinned_pem.decode("ascii"))
    ctx.check_hostname = True
    ctx.verify_mode = ssl.CERT_REQUIRED
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    return ctx


def check_pin(der: bytes, pinned_fingerprint: Optional[str]) -> str:
    """Devuelve «ok», «nuevo» (sin huella guardada) o «cambiado» (requiere confirmación del operador)."""
    if not pinned_fingerprint:
        return "nuevo"
    return "ok" if fingerprint_der(der) == pinned_fingerprint.lower() else "cambiado"
