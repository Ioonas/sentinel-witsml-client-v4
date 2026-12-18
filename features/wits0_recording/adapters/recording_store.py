"""
Grabación WITS0 en disco: SQLite (WAL) con bloques de tramas comprimidas con gzip.

Cada bloque son las tramas de una fuente guardadas en un turno, en orden de llegada:
una línea JSON por trama con la hora de llegada (`t`), los pares código→valor (`f`) y la
línea cruda (`r`). Lo grabado no depende del perfil ni del destino: se mapea al enviar.
"""
import gzip
import json
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Sequence, Tuple

from shared.sqlite_open import open_or_set_aside

Frame = Tuple[datetime, Dict[str, str], str]


_SCHEMA = """
create table if not exists blocks (
    id integer primary key autoincrement,
    source text not null,
    first_at text not null,
    last_at text not null,
    frames integer not null,
    payload blob not null
);
create index if not exists blocks_source on blocks(source, last_at, id);
"""


@dataclass(frozen=True)
class RecordingSummary:
    frames: int
    first_at: Optional[datetime]
    last_at: Optional[datetime]
    bytes: int


def _iso(t: datetime) -> str:
    return t.isoformat()


def _pack(frames: Sequence[Frame]) -> bytes:
    text = "\n".join(json.dumps({"t": _iso(t), "f": f, "r": r}, ensure_ascii=False) for t, f, r in frames)
    return gzip.compress(text.encode("utf-8"), compresslevel=6)


def _unpack(blob: bytes) -> List[dict]:
    """Tramas de un bloque; un bloque ilegible (disco dañado) se salta en vez de detener el envío."""
    try:
        return [json.loads(line) for line in gzip.decompress(blob).decode("utf-8").splitlines() if line]
    except (OSError, EOFError, UnicodeDecodeError, ValueError):
        return []


class RecordingStore:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        # Un archivo dañado se aparta y se empieza otro: la app abre igual (lo avisa el controlador).
        self._db, self.recovered_from = open_or_set_aside(self.path, _SCHEMA)

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def append(self, source: str, frames: Sequence[Frame]) -> int:
        if not frames:
            return 0
        frames = sorted(frames, key=lambda x: x[0])
        with self._lock:
            self._db.execute(
                "insert into blocks(source, first_at, last_at, frames, payload) values (?,?,?,?,?)",
                (source, _iso(frames[0][0]), _iso(frames[-1][0]), len(frames), _pack(frames)))
        return len(frames)

    def summary(self, source: str) -> RecordingSummary:
        with self._lock:
            n, first, last, size = self._db.execute(
                "select coalesce(sum(frames),0), min(first_at), max(last_at), coalesce(sum(length(payload)),0)"
                " from blocks where source=?", (source,)).fetchone()
        return RecordingSummary(n, datetime.fromisoformat(first) if first else None,
                                datetime.fromisoformat(last) if last else None, size)

    def sources(self) -> List[str]:
        with self._lock:
            return [r[0] for r in self._db.execute("select distinct source from blocks order by source")]

    def total_bytes(self) -> int:
        with self._lock:
            return self._db.execute("select coalesce(sum(length(payload)),0) from blocks").fetchone()[0]

    def frames(self, source: str, since: Optional[datetime] = None,
               until: Optional[datetime] = None) -> Iterator[Tuple[datetime, Dict[str, str]]]:
        """Tramas grabadas en orden de llegada con since <= hora < until. Lee bloque a bloque."""
        sql, args = "select id from blocks where source=?", [source]
        if since is not None:
            sql += " and last_at >= ?"
            args.append(_iso(since))
        if until is not None:
            sql += " and first_at < ?"
            args.append(_iso(until))
        with self._lock:
            ids = [r[0] for r in self._db.execute(sql + " order by first_at, id", args)]
        for block_id in ids:
            with self._lock:
                row = self._db.execute("select payload from blocks where id=?", (block_id,)).fetchone()
            if row is None:  # borrado por la retención mientras se leía
                continue
            for item in _unpack(row[0]):
                t = datetime.fromisoformat(item["t"])
                if (since is None or t >= since) and (until is None or t < until):
                    yield t, item["f"]

    def count(self, source: str, since: Optional[datetime] = None, until: Optional[datetime] = None) -> int:
        if since is None and until is None:
            return self.summary(source).frames
        return sum(1 for _ in self.frames(source, since, until))

    def last_frame(self, source: str) -> Dict[str, str]:
        """Último valor de cada código en el último bloque (como el acumulado de la consola)."""
        with self._lock:
            row = self._db.execute("select payload from blocks where source=? order by last_at desc, id desc limit 1",
                                   (source,)).fetchone()
        merged: Dict[str, str] = {}
        if row:
            for item in _unpack(row[0]):
                merged.update(item["f"])
        return merged

    def prune(self, now: datetime, days: int, max_bytes: int) -> int:
        """Borra lo más viejo de `days` y, si aún pasa de `max_bytes`, los bloques más viejos. Devuelve tramas borradas."""
        removed = 0
        cutoff = _iso(now - timedelta(days=days))
        with self._lock:
            removed += self._db.execute("select coalesce(sum(frames),0) from blocks where last_at < ?",
                                        (cutoff,)).fetchone()[0]
            self._db.execute("delete from blocks where last_at < ?", (cutoff,))
            total = self._db.execute("select coalesce(sum(length(payload)),0) from blocks").fetchone()[0]
            if total > max_bytes:
                for block_id, size, frames in self._db.execute(
                        "select id, length(payload), frames from blocks order by last_at, id").fetchall():
                    if total <= max_bytes:
                        break
                    self._db.execute("delete from blocks where id=?", (block_id,))
                    total -= size
                    removed += frames
        return removed

    def delete(self, source: str) -> int:
        with self._lock:
            n = self._db.execute("select coalesce(sum(frames),0) from blocks where source=?", (source,)).fetchone()[0]
            self._db.execute("delete from blocks where source=?", (source,))
        return n

    def rename(self, old: str, new: str) -> None:
        with self._lock:
            self._db.execute("update blocks set source=? where source=?", (new, old))

    def export_raw(self, source: str, path: Path) -> int:
        """Exporta lo grabado como texto: hora de llegada y la trama cruda tal como llegó."""
        with self._lock:
            ids = [r[0] for r in self._db.execute("select id from blocks where source=? order by first_at, id",
                                                  (source,))]
        n = 0
        with open(path, "w", encoding="utf-8", newline="\n") as out:
            for block_id in ids:
                with self._lock:
                    row = self._db.execute("select payload from blocks where id=?", (block_id,)).fetchone()
                if row is None:
                    continue
                for item in _unpack(row[0]):
                    raw = item.get("r") or "&&\n" + "\n".join(f"{c}{v}" for c, v in item["f"].items()) + "\n!!"
                    out.write(f"# {item['t']}\n{raw.strip()}\n")
                    n += 1
        return n
