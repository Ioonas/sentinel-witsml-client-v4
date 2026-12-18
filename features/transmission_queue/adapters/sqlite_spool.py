"""
Cola de transmisión en disco: SQLite (WAL) con segmentos de filas comprimidas con gzip.

Un segmento son las filas de un destino con las mismas curvas, guardadas en un
turno. Se borra solo cuando el servidor confirmó el envío. El orden es el `id`.
El servidor no acepta peticiones comprimidas (spec D-01): el gzip es solo en disco.
"""
import csv
import gzip
import io
import sqlite3
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Sequence

PENDING, QUARANTINE = "pending", "quarantine"

_SCHEMA = """
create table if not exists segments (
    id integer primary key autoincrement,
    dest_key text not null,
    well text not null, wellbore text not null, log text not null,
    mnemonics text not null, units text not null,
    first_index text not null, last_index text not null, rows integer not null,
    payload blob not null,
    created text not null,
    attempts integer not null default 0,
    state text not null default 'pending',
    last_error text not null default ''
);
create index if not exists segments_dest on segments(dest_key, state, id);
"""


@dataclass(frozen=True)
class SegmentHeader:
    well: str
    wellbore: str
    log: str
    mnemonics: tuple
    units: tuple


@dataclass
class Segment:
    id: int
    dest_key: str
    header: SegmentHeader
    rows: List[List[str]]
    first_index: str
    last_index: str
    attempts: int
    state: str
    last_error: str


@dataclass(frozen=True)
class QueueSummary:
    rows: int
    segments: int
    bytes: int
    oldest: Optional[str]
    quarantined_rows: int


def _pack(rows: Sequence[Sequence[str]]) -> bytes:
    buf = io.StringIO()
    csv.writer(buf, lineterminator="\n").writerows(rows)
    return gzip.compress(buf.getvalue().encode("utf-8"), compresslevel=6)


def _unpack(blob: bytes) -> List[List[str]]:
    return [list(r) for r in csv.reader(io.StringIO(gzip.decompress(blob).decode("utf-8")))]


class SpoolStore:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self._db.execute("pragma journal_mode=wal")
        self._db.execute("pragma synchronous=normal")
        self._db.executescript(_SCHEMA)

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def append(self, dest_key: str, header: SegmentHeader, rows: Sequence[Sequence[str]]) -> int:
        if not rows:
            return 0
        payload = _pack(rows)
        with self._lock:
            cur = self._db.execute(
                "insert into segments(dest_key, well, wellbore, log, mnemonics, units, first_index, last_index,"
                " rows, payload, created) values (?,?,?,?,?,?,?,?,?,?,?)",
                (dest_key, header.well, header.wellbore, header.log, ",".join(header.mnemonics),
                 ",".join(header.units), rows[0][0], rows[-1][0], len(rows), payload,
                 datetime.now().astimezone().isoformat(timespec="seconds")))
            return cur.lastrowid

    def pending(self, dest_key: str, max_rows: int) -> List[Segment]:
        """Segmentos pendientes más viejos, con la misma cabecera, hasta juntar max_rows (al menos uno)."""
        out: List[Segment] = []
        total = 0
        with self._lock:
            cursor = self._db.execute(
                "select id, well, wellbore, log, mnemonics, units, first_index, last_index, rows, payload,"
                " attempts, last_error from segments where dest_key=? and state=? order by id",
                (dest_key, PENDING))
            for (sid, well, wb, log, mn, un, first, last, n, blob, attempts, err) in cursor:
                header = SegmentHeader(well, wb, log, tuple(mn.split(",")), tuple(un.split(",")))
                if out and header != out[0].header:
                    break
                try:
                    rows = _unpack(blob)
                except (OSError, EOFError, UnicodeDecodeError, csv.Error):
                    self._db.execute("update segments set state=?, last_error=? where id=?",
                                     (QUARANTINE, "segmento ilegible", sid))
                    continue
                out.append(Segment(sid, dest_key, header, rows, first, last, attempts, PENDING, err))
                total += n
                if total >= max_rows:
                    break
        return out

    def scan(self, dest_key: str) -> List[Segment]:
        """Todos los segmentos pendientes del destino, en orden (para descartar lo ya enviado)."""
        out: List[Segment] = []
        while True:
            last = out[-1].id if out else 0
            with self._lock:
                ids = [r[0] for r in self._db.execute(
                    "select id from segments where dest_key=? and state=? and id>? order by id limit 200",
                    (dest_key, PENDING, last))]
            if not ids:
                return out
            out.extend(self._load(ids))

    def _load(self, ids: Sequence[int]) -> List[Segment]:
        marks = ",".join("?" * len(ids))
        with self._lock:
            rows = self._db.execute(
                "select id, dest_key, well, wellbore, log, mnemonics, units, first_index, last_index, payload,"
                f" attempts, state, last_error from segments where id in ({marks}) order by id", tuple(ids)).fetchall()
        out = []
        for (sid, key, well, wb, log, mn, un, first, last, blob, attempts, state, err) in rows:
            try:
                data = _unpack(blob)
            except (OSError, EOFError, UnicodeDecodeError, csv.Error):
                self.quarantine([sid], "segmento ilegible")
                continue
            out.append(Segment(sid, key, SegmentHeader(well, wb, log, tuple(mn.split(",")), tuple(un.split(","))),
                               data, first, last, attempts, state, err))
        return out

    def quarantined(self, dest_key: str) -> List[Segment]:
        """Lotes apartados del destino, del más viejo al más nuevo."""
        with self._lock:
            ids = [r[0] for r in self._db.execute(
                "select id from segments where dest_key=? and state=? order by id", (dest_key, QUARANTINE))]
        return self._load(ids) if ids else []

    def requeue(self, seg_id: int, rows: Sequence[Sequence[str]]) -> None:
        """Vuelve a la cola un lote de cuarentena (corregido). Conserva su lugar: sale antes que lo más nuevo."""
        if not rows:
            self.delete([seg_id])
            return
        with self._lock:
            self._db.execute("update segments set state='pending', last_error='', payload=?, rows=?, first_index=?,"
                             " last_index=? where id=?", (_pack(rows), len(rows), rows[0][0], rows[-1][0], seg_id))

    def last_index(self, dest_key: str) -> Optional[str]:
        with self._lock:
            row = self._db.execute("select last_index from segments where dest_key=? order by id desc limit 1",
                                   (dest_key,)).fetchone()
        return row[0] if row else None

    def _many(self, sql: str, ids: Sequence[int], *params) -> None:
        if not ids:
            return
        marks = ",".join("?" * len(ids))
        with self._lock:
            self._db.execute(sql.format(marks=marks), (*params, *ids))

    def delete(self, ids: Sequence[int]) -> None:
        self._many("delete from segments where id in ({marks})", ids)

    def fail(self, ids: Sequence[int], error: str) -> None:
        self._many("update segments set attempts=attempts+1, last_error=? where id in ({marks})", ids, error)

    def quarantine(self, ids: Sequence[int], error: str) -> None:
        self._many("update segments set state='quarantine', last_error=? where id in ({marks})", ids, error)

    def replace_rows(self, seg_id: int, rows: Sequence[Sequence[str]],
                     header: Optional["SegmentHeader"] = None) -> None:
        """Reemplaza las filas de un segmento; con header, también sus mnemónicos y unidades."""
        if not rows:
            self.delete([seg_id])
            return
        with self._lock:
            self._db.execute("update segments set payload=?, rows=?, first_index=?, last_index=? where id=?",
                             (_pack(rows), len(rows), rows[0][0], rows[-1][0], seg_id))
            if header is not None:
                self._db.execute("update segments set mnemonics=?, units=? where id=?",
                                 (",".join(header.mnemonics), ",".join(header.units), seg_id))

    def summary(self, dest_key: str) -> QueueSummary:
        with self._lock:
            rows, segs, size, oldest = self._db.execute(
                "select coalesce(sum(rows),0), count(*), coalesce(sum(length(payload)),0), min(created)"
                " from segments where dest_key=? and state='pending'", (dest_key,)).fetchone()
            quarantined = self._db.execute(
                "select coalesce(sum(rows),0) from segments where dest_key=? and state='quarantine'",
                (dest_key,)).fetchone()[0]
        return QueueSummary(rows, segs, size, oldest, quarantined)

    def discard(self, dest_key: str) -> int:
        with self._lock:
            n = self._db.execute("select coalesce(sum(rows),0) from segments where dest_key=?", (dest_key,)).fetchone()[0]
            self._db.execute("delete from segments where dest_key=?", (dest_key,))
        return n

    def size_bytes(self) -> int:
        return sum(p.stat().st_size for p in (self.path, Path(f"{self.path}-wal"), Path(f"{self.path}-shm"))
                   if p.exists())

    def vacuum_if_empty(self) -> bool:
        """Devuelve el espacio al disco, solo con la cola vacía (incluida la cuarentena)."""
        with self._lock:
            if self._db.execute("select count(*) from segments").fetchone()[0]:
                return False
            self._db.execute("pragma wal_checkpoint(truncate)")
            self._db.execute("vacuum")
            self._db.execute("pragma wal_checkpoint(truncate)")
        return True
