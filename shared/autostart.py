"""
Abrir la app al iniciar sesión en Windows: valor en HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run.

Solo toca la cuenta del usuario (no requiere administrador). En otros sistemas no hace nada
y `supported` es False. El registro se inyecta para poder probarlo fuera de Windows.
"""
import sys
from typing import Optional

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "Sentinel WITSML Client"
STARTUP_FLAG = "--al-iniciar"  # la app sabe que la abrió Windows (sin splash largo, reanuda sola)


class WinRegistry:
    """HKCU con winreg."""

    def __init__(self) -> None:
        import winreg  # solo existe en Windows
        self._w = winreg

    def get(self, key: str, name: str) -> Optional[str]:
        try:
            with self._w.OpenKey(self._w.HKEY_CURRENT_USER, key) as k:
                return self._w.QueryValueEx(k, name)[0]
        except OSError:
            return None

    def set(self, key: str, name: str, value: str) -> None:
        with self._w.CreateKey(self._w.HKEY_CURRENT_USER, key) as k:
            self._w.SetValueEx(k, name, 0, self._w.REG_SZ, value)

    def delete(self, key: str, name: str) -> None:
        try:
            with self._w.OpenKey(self._w.HKEY_CURRENT_USER, key, 0, self._w.KEY_SET_VALUE) as k:
                self._w.DeleteValue(k, name)
        except OSError:
            pass


def default_registry():
    if sys.platform != "win32":
        return None
    try:
        return WinRegistry()
    except ImportError:
        return None


def default_command() -> str:
    """El ejecutable empaquetado; en desarrollo, python con main.py."""
    if getattr(sys, "frozen", False):
        return sys.executable
    from pathlib import Path
    return f'{sys.executable}" "{Path(__file__).resolve().parent.parent / "main.py"}'


class Autostart:
    def __init__(self, registry=None, command: str = "") -> None:
        self.registry = registry
        self.command = command or default_command()

    @property
    def supported(self) -> bool:
        return self.registry is not None

    def _value(self) -> str:
        return f'"{self.command}" {STARTUP_FLAG}'

    def is_enabled(self) -> bool:
        return self.supported and self.registry.get(RUN_KEY, VALUE_NAME) == self._value()

    def set_enabled(self, enabled: bool) -> None:
        if not self.supported:
            return
        if enabled:
            self.registry.set(RUN_KEY, VALUE_NAME, self._value())
        else:
            self.registry.delete(RUN_KEY, VALUE_NAME)
