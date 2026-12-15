"""
XML de las operaciones que fallaron: lo enviado (XMLin y OptionsIn) y la respuesta
tal cual, o el error de red. Archivo aparte de audit.jsonl para que el volumen del
XML nunca desplace el historial. Las operaciones correctas no se guardan aquí.
"""
import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Optional

from features.audit.adapters.archive import compress_older_than, read_archives
from features.audit.adapters.rotation import files_newest_first, rotate

MAX_BYTES = 20 * 1024 * 1024
KEEP = 5


class AuditXmlStore:
    def __init__(self, path: Path, *, max_bytes: int = MAX_BYTES, keep: int = KEEP) -> None:
        self.path = Path(path)
        self.max_bytes, self.keep = max_bytes, keep
        self._lock = threading.Lock()

    def put(self, entry_id: str, *, xml_in: str, options_in: str, response: str, error: str,
            time: Optional[datetime] = None) -> None:
        when = (time or datetime.now().astimezone()).isoformat(timespec="seconds")
        line = json.dumps({"id": entry_id, "time": when, "xml_in": xml_in, "options_in": options_in,
                           "response": response, "error": error}, ensure_ascii=False) + "\n"
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            if self.path.exists() and self.path.stat().st_size + len(line.encode()) > self.max_bytes:
                rotate(self.path, self.keep)
            with self.path.open("a", encoding="utf-8") as f:
                f.write(line)

    def get(self, entry_id: str) -> Optional[dict]:
        if not entry_id:
            return None
        needle = f'"id": "{entry_id}"'
        with self._lock:
            for path in files_newest_first(self.path, self.keep):
                if not path.exists():
                    continue
                with path.open(encoding="utf-8") as f:
                    for line in f:
                        if needle in line[:80]:
                            try:
                                return json.loads(line)
                            except ValueError:
                                return None
        for d in read_archives(self.path.parent, self.path.stem):  # errores ya comprimidos
            if d.get("id") == entry_id:
                return d
        return None

    def compress(self, days: int, now: datetime) -> int:
        with self._lock:
            return compress_older_than(self.path, days, now, self.path.stem)
