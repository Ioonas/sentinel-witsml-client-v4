"""
Un emisor por destino: prepara su log, envía sus lotes y decide cuándo reintentar.

Cada destino tiene su cola (la del LogFeeder) y su estado, de modo que un servidor
caído o lento no frena a los demás. Las esperas siguen SendPolicy (destinations.py).
"""
import queue
import time
from datetime import datetime
from typing import Callable, Dict, Optional

from features.channel_mapping.application.feeder import LogFeeder
from features.wits0_ingestion.domain.destinations import Destination, SendPolicy

READY, SENDING, WAITING, AUTH, DATA_ERROR, PAUSED = "ready", "sending", "waiting", "auth", "data_error", "paused"
MAX_BATCHES_PER_SEND = 20  # acota cuánto trabaja cada turno cuando hay atraso


class DestinationSender:
    def __init__(self, destination: Destination, feeder: LogFeeder, *,
                 clock: Callable[[], float] = time.monotonic, policy: Optional[SendPolicy] = None,
                 prepared: bool = False, before_prepare: Optional[Callable[[], None]] = None) -> None:
        self.destination, self.feeder, self.clock = destination, feeder, clock
        self.policy = policy or SendPolicy()
        self.state = READY if destination.enabled else PAUSED
        self.message = ""
        self.errors = 0
        self.latency_ms: Optional[int] = None
        self._prepared = prepared  # True si el log ya se preparó fuera (envío heredado a un solo log)
        self._next_try = 0.0
        # Las tramas entran por esta bandeja (hilo de la interfaz) y pasan al LogFeeder solo en el hilo
        # que envía: así la cola del feeder nunca la tocan dos hilos a la vez.
        self._inbox: "queue.SimpleQueue[tuple]" = queue.SimpleQueue()
        self.before_prepare = before_prepare  # p. ej. leer los límites del servidor con GetCap

    def on_frame(self, frame: Dict[str, str], received: datetime) -> None:
        if not self.destination.enabled:
            self.state = PAUSED
            return
        self._inbox.put((frame, received))

    def _drain(self) -> None:
        while True:
            try:
                frame, received = self._inbox.get_nowait()
            except queue.Empty:
                return
            self.feeder.on_frame(frame, received)

    def persist(self) -> int:
        """Pasa a la cola en disco lo que llegó (también con el destino esperando o detenido)."""
        self._drain()
        return self.feeder.commit()

    def _resume(self) -> None:
        self.policy.reset()
        self._next_try = 0.0
        self.state = READY if self.destination.enabled else PAUSED
        self.message = ""

    def set_aside(self) -> int:
        """Rechazo de datos: aparta el lote a cuarentena y sigue con lo demás."""
        n = self.feeder.buffer.set_aside(self.message)
        self._resume()
        return n

    def discard_next(self) -> int:
        """Rechazo de datos: descarta el lote rechazado y sigue con lo demás."""
        n = self.feeder.buffer.discard_next()
        self._resume()
        return n

    def due(self, now: Optional[float] = None) -> bool:
        now = self.clock() if now is None else now
        if not self.destination.enabled or self.state in (AUTH, DATA_ERROR, SENDING):
            return False
        if self.state == WAITING and now < self._next_try:
            return False
        return not self._prepared or self.feeder.pending > 0 or not self._inbox.empty()

    def retry(self) -> None:
        """Acción del usuario: reanuda un destino detenido (contraseña nueva, dato corregido)."""
        self.policy.reset()
        self._next_try = 0.0
        self.state = READY if self.destination.enabled else PAUSED
        self.message = ""

    def _fail(self, exc: BaseException) -> None:
        outcome = self.policy.classify(exc)
        self.errors += 1
        self.message = outcome.message
        self.feeder.stats.last_error = outcome.message
        if outcome.kind == "auth":
            self.state = AUTH
        elif outcome.kind == "data":
            self.state = DATA_ERROR
        else:
            self.state = WAITING
            self._next_try = self.clock() + outcome.wait_s

    def send_once(self) -> int:
        """Un turno de envío (prepara el log si hace falta). Devuelve las filas enviadas."""
        self.state = SENDING
        sent = 0
        self._drain()
        try:
            if not self._prepared:
                if self.before_prepare is not None:
                    self.before_prepare()
                try:
                    self.feeder.prepare()
                except ValueError as exc:  # el log existe con otras curvas o el perfil tiene errores
                    self.errors += 1
                    self.state, self.message = DATA_ERROR, str(exc)
                    return 0
                self._prepared = True
            for _ in range(MAX_BATCHES_PER_SEND):
                started = self.clock()
                n = self.feeder.send_batch()
                if n == 0:
                    break
                self.latency_ms = int(round((self.clock() - started) * 1000))
                sent += n
        except Exception as exc:  # noqa: BLE001 - se clasifica: red, saturación, credencial o datos
            self._fail(exc)
            return sent
        self.policy.reset()
        self.state, self.message = READY, ""
        return sent

    def snapshot(self) -> dict:
        s = self.feeder.stats
        queue = {}
        summary = getattr(self.feeder.buffer, "summary", None)
        if summary is not None:
            q = summary()
            queue = {"queued_rows": q.rows + len(getattr(self.feeder.buffer, "_open", [])),
                     "queued_bytes": q.bytes, "oldest": q.oldest, "quarantined": q.quarantined_rows,
                     "refused": self.feeder.buffer.refused}
        return {**queue, "name": self.destination.name, "server": self.destination.server_label(),
                "log": self.destination.log, "state": self.state, "message": self.message,
                "sent_rows": s.sent_rows, "batches": s.batches, "pending": self.feeder.pending + self._inbox.qsize(),
                "errors": self.errors, "dropped": s.dropped, "latency_ms": self.latency_ms,
                "last_index": s.last_index, "out_of_order": s.out_of_order, "without_index": s.without_index,
                "out_of_range": s.out_of_range}
