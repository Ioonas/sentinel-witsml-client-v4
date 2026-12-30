"""Pruebas del prototipo de huella TLS fijada: certificados autofirmados reales y servidor HTTPS local."""
import datetime
import socket
import ssl
import threading
from pathlib import Path

import pytest

cryptography = pytest.importorskip("cryptography")
from cryptography import x509  # noqa: E402
from cryptography.hazmat.primitives import hashes, serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402
from cryptography.x509.oid import NameOID  # noqa: E402

from migracion.prototipos.tls_pin import (  # noqa: E402
    check_pin, fetch_peer_certificate, fingerprint_der, pinned_context,
)


def _self_signed(tmp: Path, name: str):
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(minutes=5))
            .not_valid_after(now + datetime.timedelta(days=2))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), critical=False)
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .sign(key, hashes.SHA256()))
    cert_path, key_path = tmp / f"{name}.crt", tmp / f"{name}.key"
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
    return cert_path, key_path, cert.public_bytes(serialization.Encoding.PEM), cert.public_bytes(serialization.Encoding.DER)


class _TlsServer:
    """Servidor TLS de una conexión, en un hilo, con el certificado indicado."""

    def __init__(self, cert_path: Path, key_path: Path):
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(cert_path, key_path)
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(5)
        self.port = self.sock.getsockname()[1]
        self.ctx = ctx
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _serve(self):
        while True:
            try:
                raw, _ = self.sock.accept()
            except OSError:
                return
            try:
                with self.ctx.wrap_socket(raw, server_side=True) as tls:
                    tls.recv(16)
            except (ssl.SSLError, OSError):
                pass
            finally:
                raw.close()

    def close(self):
        self.sock.close()


@pytest.fixture
def certs(tmp_path):
    return _self_signed(tmp_path, "servidor"), _self_signed(tmp_path, "otro")


def test_preflight_fingerprint_equals_the_server_certificate_hash(certs):
    (cert, key, _, der), _ = certs
    srv = _TlsServer(cert, key)
    try:
        assert fingerprint_der(fetch_peer_certificate("127.0.0.1", srv.port)) == fingerprint_der(der)
    finally:
        srv.close()


def test_pinned_context_accepts_the_pinned_server(certs):
    (cert, key, pem, _), _ = certs
    srv = _TlsServer(cert, key)
    try:
        ctx = pinned_context(pem)
        with socket.create_connection(("127.0.0.1", srv.port), timeout=5) as raw:
            with ctx.wrap_socket(raw, server_hostname="localhost") as tls:
                assert tls.version() in ("TLSv1.2", "TLSv1.3")
    finally:
        srv.close()


def test_pinned_context_rejects_a_different_certificate(certs):
    (cert, key, _, _), (other_cert, other_key, other_pem, _) = certs
    srv = _TlsServer(other_cert, other_key)  # el servidor presenta otro certificado
    try:
        ctx = pinned_context(certs[0][2])  # el cliente solo confía en el primero
        with pytest.raises(ssl.SSLCertVerificationError):
            with socket.create_connection(("127.0.0.1", srv.port), timeout=5) as raw:
                with ctx.wrap_socket(raw, server_hostname="localhost"):
                    pass
    finally:
        srv.close()


def test_pinned_context_rejects_a_wrong_hostname(certs):
    (cert, key, pem, _), _ = certs
    srv = _TlsServer(cert, key)
    try:
        ctx = pinned_context(pem)
        with pytest.raises(ssl.SSLCertVerificationError):
            with socket.create_connection(("127.0.0.1", srv.port), timeout=5) as raw:
                with ctx.wrap_socket(raw, server_hostname="otro.ejemplo"):
                    pass
    finally:
        srv.close()


def test_check_pin_asks_again_when_the_certificate_changes(certs):
    (_, _, _, der), (_, _, _, other_der) = certs
    pinned = fingerprint_der(der)
    assert check_pin(der, pinned) == "ok"
    assert check_pin(other_der, pinned) == "cambiado"
    assert check_pin(der, None) == "nuevo"
    assert check_pin(der, pinned.upper()) == "ok"  # la comparación no depende de mayúsculas
