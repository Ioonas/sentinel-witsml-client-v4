"""
Contraseñas de servidores WMLS guardadas en este equipo.

En Windows se cifran con DPAPI (CryptProtectData, alcance del usuario), como fija la
propuesta técnica del ecosistema («Almacén local (DPAPI)»). Solo ese usuario de
Windows, en ese equipo, puede descifrarlas. En otros sistemas no se guardan: se
piden en cada sesión. Nunca se escriben en config.json ni en los registros.
"""
import base64
import json
import os
import sys
from pathlib import Path
from typing import Callable, Dict, Optional, Protocol

FILE_NAME = "secrets.json"


class SecretStore(Protocol):
    def get(self, key: str) -> Optional[str]: ...
    def put(self, key: str, value: str) -> None: ...
    def delete(self, key: str) -> None: ...


class MemorySecretStore:
    """Solo para esta sesión: nada llega al disco."""

    def __init__(self) -> None:
        self._values: Dict[str, str] = {}

    def get(self, key: str) -> Optional[str]:
        return self._values.get(key)

    def put(self, key: str, value: str) -> None:
        self._values[key] = value

    def delete(self, key: str) -> None:
        self._values.pop(key, None)


def _dpapi(protect: bool) -> Callable[[bytes], bytes]:
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    ui_forbidden = 0x1  # CRYPTPROTECT_UI_FORBIDDEN

    def run(data: bytes) -> bytes:
        buf = ctypes.create_string_buffer(data, len(data))
        src = Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
        out = Blob()
        fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
        args = (ctypes.byref(src), "Sentinel WITSML Client" if protect else None, None, None, None,
                ui_forbidden, ctypes.byref(out))
        if not fn(*args):
            raise OSError(ctypes.GetLastError(), "DPAPI no pudo procesar el secreto")
        try:
            return ctypes.string_at(out.pbData, out.cbData)
        finally:
            kernel32.LocalFree(out.pbData)

    return run


class DpapiSecretStore:
    def __init__(self, path: Path, *, protect: Optional[Callable[[bytes], bytes]] = None,
                 unprotect: Optional[Callable[[bytes], bytes]] = None) -> None:
        self.path = Path(path)
        self._protect = protect or _dpapi(True)
        self._unprotect = unprotect or _dpapi(False)

    def _read(self) -> Dict[str, str]:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _write(self, data: Dict[str, str]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
        os.replace(tmp, self.path)

    def get(self, key: str) -> Optional[str]:
        blob = self._read().get(key)
        if blob is None:
            return None
        try:
            return self._unprotect(base64.b64decode(blob)).decode("utf-8")
        except (OSError, ValueError):
            return None  # cifrado por otro usuario o equipo: se vuelve a pedir

    def put(self, key: str, value: str) -> None:
        data = self._read()
        data[key] = base64.b64encode(self._protect(value.encode("utf-8"))).decode("ascii")
        self._write(data)

    def delete(self, key: str) -> None:
        data = self._read()
        if data.pop(key, None) is not None:
            self._write(data)


def default_secret_store(directory: Path) -> SecretStore:
    if sys.platform == "win32":
        return DpapiSecretStore(Path(directory) / FILE_NAME)
    return MemorySecretStore()
