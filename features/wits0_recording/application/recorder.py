"""
Grabador de tramas WITS0: junta en memoria lo que llega (cualquier hilo) y lo guarda en
disco por fuente en cada turno. Si el disco falla, deja de grabar y lo informa en
`failed`; la recepción y el envío siguen.
"""
import threading
from datetime import datetime
from typing import Dict, List

from features.wits0_recording.adapters.recording_store import Frame, RecordingStore


class Recorder:
    def __init__(self, store: RecordingStore) -> None:
        self.store = store
        self.enabled = True
        self.failed = ""
        self._lock = threading.Lock()
        self._pending: Dict[str, List[Frame]] = {}

    @property
    def pending(self) -> int:
        with self._lock:
            return sum(len(v) for v in self._pending.values())

    def add(self, source: str, received: datetime, frame: Dict[str, str], raw: str) -> None:
        if not self.enabled or self.failed:
            return
        with self._lock:
            self._pending.setdefault(source, []).append((received, dict(frame), raw))

    def flush(self) -> int:
        with self._lock:
            pending, self._pending = self._pending, {}
        saved = 0
        for source, frames in pending.items():
            try:
                saved += self.store.append(source, frames)
            except Exception as exc:  # sqlite3.Error, disco lleno, archivo bloqueado
                self.failed = str(exc) or type(exc).__name__
                return saved
        return saved

    def reset(self) -> None:
        """Vuelve a intentar grabar (p. ej. tras liberar espacio o cambiar la carpeta)."""
        self.failed = ""
