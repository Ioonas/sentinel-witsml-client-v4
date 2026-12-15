"""
Registro de auditoría en JSON Lines con rotación por tamaño. Seguro entre hilos:
lo usan el panel WMLS y los envíos en tiempo real a la vez.
"""
import json
import threading
from collections import deque
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Callable, Deque, List

from features.audit.adapters.archive import compress_older_than, read_archives
from features.audit.adapters.rotation import rotate
from features.audit.domain.entry import AuditEntry

MAX_BYTES = 10 * 1024 * 1024
KEEP = 5
MEMORY = 5000


class AuditLog:
    def __init__(self, path: Path, *, max_bytes: int = MAX_BYTES, keep: int = KEEP) -> None:
        self.path = Path(path)
        self.max_bytes, self.keep = max_bytes, keep
        self._lock = threading.Lock()
        self._listeners: List[Callable[[AuditEntry], None]] = []
        self._recent: Deque[AuditEntry] = deque(self._read_tail(), maxlen=MEMORY)

    def _read_tail(self) -> List[AuditEntry]:
        out: List[AuditEntry] = []
        for path in [self.path.with_name(f"{self.path.name}.1"), self.path]:
            if not path.exists():
                continue
            for line in path.read_text(encoding="utf-8").splitlines():
                try:
                    out.append(AuditEntry(**json.loads(line)))
                except (ValueError, TypeError):
                    continue  # una línea dañada no impide leer el resto
        return out[-MEMORY:]

    def subscribe(self, listener: Callable[[AuditEntry], None]) -> None:
        self._listeners.append(listener)

    def append(self, entry: AuditEntry) -> None:
        line = json.dumps(asdict(entry), ensure_ascii=False) + "\n"
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            if self.path.exists() and self.path.stat().st_size + len(line.encode()) > self.max_bytes:
                self._rotate()
            with self.path.open("a", encoding="utf-8") as f:
                f.write(line)
            self._recent.append(entry)
        for listener in list(self._listeners):
            listener(entry)

    def _rotate(self) -> None:
        rotate(self.path, self.keep)

    def compress(self, days: int, now: datetime) -> int:
        """Pasa a .gz mensuales lo más viejo que `days` (ver archive.py). Devuelve cuántas entradas."""
        with self._lock:
            return compress_older_than(self.path, days, now, self.path.stem)

    def archived(self) -> List[AuditEntry]:
        """Entradas ya comprimidas, de la más vieja a la más nueva."""
        out = []
        for d in read_archives(self.path.parent, self.path.stem):
            try:
                out.append(AuditEntry(**d))
            except TypeError:
                continue
        return out

    def recent(self, limit: int = MEMORY) -> List[AuditEntry]:
        """Las más recientes primero."""
        with self._lock:
            return list(reversed(self._recent))[:limit]
