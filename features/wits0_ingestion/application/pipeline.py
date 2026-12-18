"""
Une una fuente WITS0 con su envío al DataStore.

El hilo del transporte solo ensambla tramas y las encola: nunca espera a la
red. `dispatch()` reparte las tramas a todos los destinos (cada uno con su cola)
y el controlador hace enviar a cada destino en su propio trabajo.
"""
import queue
import threading
from datetime import datetime, timezone
from typing import Callable, Dict, Iterator, List, Optional, Tuple

from features.channel_mapping.application.feeder import LogFeeder
from features.wits0_ingestion.application.fanout import DestinationSender
from features.wits0_ingestion.domain.destinations import Destination
from features.wits0_ingestion.domain.frames import FrameAssembler
from features.wits0_ingestion.domain.metrics import StreamMetrics

BACKFILL_PER_PULSE = 2000  # tramas grabadas repartidas por pulso al enviar lo grabado


class Pipeline:
    def __init__(self, transport, senders=None, *,
                 on_raw: Callable[[bytes], None] = lambda b: None,
                 on_frame: Callable[[Dict[str, str]], None] = lambda f: None,
                 on_status: Callable[[str, str], None] = lambda s, d: None,
                 on_received: Callable[[Dict[str, str], datetime, str], None] = lambda f, t, r: None) -> None:
        if isinstance(senders, LogFeeder):  # un solo log: destino «Principal»
            senders = [DestinationSender(Destination("Principal", log=senders.target.log_uid), senders, prepared=True)]
        self.transport = transport
        self.senders: List[DestinationSender] = list(senders or [])
        self.assembler = FrameAssembler()
        self.metrics = StreamMetrics()
        self._queue: "queue.Queue[tuple]" = queue.Queue()
        self._on_raw, self._on_frame, self._on_status = on_raw, on_frame, on_status
        self._on_received = on_received  # grabación WITS0: toda trama real, se envíe o no
        self._lock = threading.Lock()    # ordena la llegada de tramas con add_senders()
        self._backfill: Optional[Iterator[Tuple[datetime, Dict[str, str]]]] = None
        self.backfill_total = 0
        self.backfill_sent = 0

    @property
    def sending(self) -> bool:
        return bool(self.senders)

    @property
    def feeder(self) -> Optional[LogFeeder]:
        """El primer destino (compatibilidad con el envío a un solo log)."""
        return self.senders[0].feeder if self.senders else None

    @property
    def queued(self) -> int:
        return self._queue.qsize()

    def start(self) -> None:
        self.transport.start(self._bytes, self._on_status)

    def stop(self) -> None:
        self.transport.stop()
        self.metrics.stop()

    def _bytes(self, chunk: bytes) -> None:  # hilo del transporte
        self._on_raw(chunk)
        self.metrics.on_bytes(len(chunk))
        for frame, raw in self.assembler.feed_with_raw(chunk):
            self.metrics.on_frame()
            with self._lock:
                received = datetime.now(timezone.utc)
                self._on_received(frame, received, raw)
                if self.senders:
                    self._queue.put((frame, received))
            self._on_frame(frame)

    def add_senders(self, senders: List[DestinationSender]) -> datetime:
        """
        Empieza a enviar sin cortar la recepción. Devuelve el corte: lo recibido antes ya está
        en la grabación (para enviarlo como lo grabado) y lo de después va por la cola en vivo.
        """
        with self._lock:
            self.senders.extend(senders)
            return datetime.now(timezone.utc)

    def remove_senders(self) -> List[DestinationSender]:
        """Deja de enviar y sigue recibiendo (y grabando). Devuelve los emisores que tenía."""
        with self._lock:
            senders, self.senders = self.senders, []
        self.cancel_backfill()
        return senders

    # ---- lo grabado ---------------------------------------------------------

    def backfill(self, frames: Iterator[Tuple[datetime, Dict[str, str]]], total: int) -> None:
        """Tramas grabadas que se reparten, en orden y por tandas, antes que la cola en vivo."""
        self._backfill, self.backfill_total, self.backfill_sent = iter(frames), total, 0

    @property
    def backfill_left(self) -> int:
        return max(0, self.backfill_total - self.backfill_sent) if self._backfill is not None else 0

    @property
    def backfill_done(self) -> bool:
        return self._backfill is None

    def cancel_backfill(self) -> int:
        left = self.backfill_left
        self._backfill = None
        return left

    def _dispatch_backfill(self) -> int:
        n = 0
        while n < BACKFILL_PER_PULSE:
            try:
                received, frame = next(self._backfill)
            except StopIteration:
                self._backfill = None
                break
            for sender in self.senders:
                sender.on_frame(frame, received)
            n += 1
        self.backfill_sent += n
        if self._backfill is not None and self.backfill_sent >= self.backfill_total:
            # Se terminó la cuenta: se confirma que no queda nada (sin esperar al pulso siguiente).
            try:
                received, frame = next(self._backfill)
            except StopIteration:
                self._backfill = None
            else:
                self._backfill = _chain_one((received, frame), self._backfill)
                self.backfill_total += 1
        return n

    def inject(self, data: bytes) -> int:
        """Trama de prueba: llega a la consola y a la tabla, nunca a los destinos ni a las métricas."""
        self._on_raw(b"[prueba] " + data)
        frames = FrameAssembler().feed(data)  # ensamblador aparte: no mezcla con el flujo real
        for frame in frames:
            self._on_frame(frame)
        return len(frames)

    def dispatch(self) -> int:
        """
        Reparte a todos los destinos: primero una tanda de lo grabado (si hay) y, cuando lo grabado
        se terminó, las tramas en vivo encoladas. Devuelve cuántas tramas repartió.
        """
        if self._backfill is not None:
            return self._dispatch_backfill()
        n = 0
        while True:
            try:
                frame, received = self._queue.get_nowait()
            except queue.Empty:
                return n
            for sender in self.senders:
                sender.on_frame(frame, received)
            n += 1

    def pump(self) -> int:
        """Reparte y envía en serie a cada destino listo (pruebas y cierre). Devuelve filas enviadas."""
        self.dispatch()
        return sum(s.send_once() for s in self.senders if s.due())


def _chain_one(first, rest):
    yield first
    yield from rest
