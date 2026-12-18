"""
Buffer de filas de un destino respaldado por la cola en disco.

Tiene la interfaz de RowBatcher (add, take, requeue, resume_after, pending) para que
el LogFeeder no cambie su lógica, más commit() (guardar el turno), ack() (borrar lo
que el servidor confirmó), set_aside() y discard_next() (salidas ante un rechazo).
Las filas que llegan se juntan en memoria y se guardan como segmento en cada turno.
"""
from typing import Callable, List, Optional, Sequence, Tuple

from features.channel_mapping.domain.mapping import _after, index_key
from features.transmission_queue.adapters.sqlite_spool import SegmentHeader, SpoolStore


class SpoolBuffer:
    def __init__(self, store: SpoolStore, dest_key: str, *, time_index: bool,
                 header_fn: Optional[Callable[[], SegmentHeader]] = None) -> None:
        self.store, self.dest_key, self._time = store, dest_key, time_index
        self.header_fn = header_fn
        self.accepting = True
        self.refused = 0
        self.rejected = 0
        self._open: List[List[str]] = []
        self._stored = store.summary(dest_key).rows
        last = store.last_index(dest_key)
        # Una cola que dejó un perfil con otra clase de índice (tiempo ↔ profundidad) no fija el orden.
        self._last = self._key(last) if last else None
        self.taken_header: Optional[SegmentHeader] = None
        self._taken: List[Tuple[int, int, int]] = []  # (segmento, filas tomadas, filas del segmento)
        self._taken_rows: List[List[str]] = []
        self._failed_ids: List[int] = []

    def _key(self, index: str):
        """Clave de orden, o None si el índice es de la otra clase (fecha frente a profundidad)."""
        return index_key(index, self._time)

    @property
    def pending(self) -> int:
        return self._stored + len(self._open)

    def add(self, row: Sequence[str]) -> bool:
        key = self._key(row[0])
        if key is None or (self._last is not None and key <= self._last):
            self.rejected += 1
            return False
        if not self.accepting:
            self.refused += 1   # sin espacio de reserva: se cuenta y no se guarda (se conserva lo viejo)
            return True
        self._last = key
        self._open.append(list(row))
        return True

    def commit(self) -> int:
        if not self._open:
            return 0
        rows, self._open = self._open, []
        self.store.append(self.dest_key, self.header_fn(), rows)
        self._stored += len(rows)
        return len(rows)

    def take(self, max_nodes: int, max_points: int, width: int) -> List[List[str]]:
        self.commit()
        self._taken, self._taken_rows, self.taken_header = [], [], None
        first = self.store.pending(self.dest_key, 1)
        if not first:
            return []
        header = first[0].header
        limit = min(max_nodes or 10 ** 9, max(1, (max_points or 10 ** 12) // max(1, len(header.mnemonics))))
        for seg in self.store.pending(self.dest_key, limit):
            room = limit - len(self._taken_rows)
            part = seg.rows[:room]
            self._taken.append((seg.id, len(part), len(seg.rows)))
            self._taken_rows.extend(part)
            if len(self._taken_rows) >= limit:
                break
        self.taken_header = header
        return list(self._taken_rows)

    def ack(self) -> None:
        """El servidor confirmó el lote tomado: se borra de la cola."""
        for seg_id, used, total in self._taken:
            if used >= total:
                self.store.delete([seg_id])
            else:
                rest = next(s for s in self.store.pending(self.dest_key, 10 ** 9) if s.id == seg_id).rows[used:]
                self.store.replace_rows(seg_id, rest)
        self._stored -= len(self._taken_rows)
        self._taken, self._taken_rows, self._failed_ids = [], [], []

    def requeue(self, batch: List[List[str]]) -> None:
        """El lote no salió: sigue en la cola tal cual; se anota el intento."""
        self._failed_ids = [seg_id for seg_id, _, _ in self._taken]
        self.store.fail(self._failed_ids, "")
        self._taken, self._taken_rows = [], []

    def _next_ids(self) -> List[int]:
        if self._failed_ids:
            return self._failed_ids
        first = self.store.pending(self.dest_key, 1)
        return [first[0].id] if first else []

    def _rows_of(self, ids: List[int]) -> int:
        return sum(len(s.rows) for s in self.store.scan(self.dest_key) if s.id in ids)

    def set_aside(self, error: str) -> int:
        """Aparta a cuarentena los segmentos del lote rechazado. Devuelve cuántas filas."""
        ids = self._next_ids()
        n = self._rows_of(ids)
        self.store.quarantine(ids, error)
        self._stored -= n
        self._failed_ids = []
        return n

    def discard_next(self) -> int:
        ids = self._next_ids()
        n = self._rows_of(ids)
        self.store.delete(ids)
        self._stored -= n
        self._failed_ids = []
        return n

    def drop_oldest(self, n: int) -> int:  # interfaz de RowBatcher; la cola en disco no descarta
        return 0

    def resume_after(self, last_index: str) -> int:
        """El log ya tiene datos hasta last_index: borra de la cola lo que no lo supera."""
        self.commit()
        last = self._key(last_index)
        if last is None:  # el log trae otra clase de índice: lo explica prepare(); aquí no se borra nada
            return 0
        dropped = 0
        for seg in self.store.scan(self.dest_key):
            first = self._key(seg.first_index)
            if first is None:  # filas de otra clase de índice: se quedan con su cabecera
                continue
            if first > last:
                break
            keep = [r for r in seg.rows if _after(self._key(r[0]), last)]
            dropped += len(seg.rows) - len(keep)
            self.store.replace_rows(seg.id, keep)
        self._stored -= dropped
        if self._last is None or last > self._last:
            self._last = last
        self.rejected += dropped
        return dropped

    def summary(self):
        return self.store.summary(self.dest_key)
