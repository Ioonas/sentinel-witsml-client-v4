"""
Une una fuente WITS0 con su envío al DataStore.

El hilo del transporte solo ensambla tramas y las encola: nunca espera a la
red. `pump()` corre en otro hilo (un temporizador del controlador), pasa las
tramas al LogFeeder y envía lotes.
"""
import queue
from datetime import datetime, timezone
from typing import Callable, Dict, Optional

from features.channel_mapping.application.feeder import LogFeeder
from features.wits0_ingestion.domain.frames import FrameAssembler

MAX_BATCHES_PER_PUMP = 20  # acota cuánto trabaja cada pulso cuando hay atraso


class Pipeline:
    def __init__(self, transport, feeder: Optional[LogFeeder], *,
                 on_raw: Callable[[bytes], None] = lambda b: None,
                 on_frame: Callable[[Dict[str, str]], None] = lambda f: None,
                 on_status: Callable[[str, str], None] = lambda s, d: None) -> None:
        self.transport, self.feeder = transport, feeder
        self.assembler = FrameAssembler()
        self._queue: "queue.Queue[tuple]" = queue.Queue()
        self._on_raw, self._on_frame, self._on_status = on_raw, on_frame, on_status

    @property
    def queued(self) -> int:
        return self._queue.qsize()

    def start(self) -> None:
        self.transport.start(self._bytes, self._on_status)

    def stop(self) -> None:
        self.transport.stop()

    def _bytes(self, chunk: bytes) -> None:  # hilo del transporte
        self._on_raw(chunk)
        for frame in self.assembler.feed(chunk):
            if self.feeder is not None:
                self._queue.put((frame, datetime.now(timezone.utc)))
            self._on_frame(frame)

    def pump(self) -> int:
        """Pasa las tramas encoladas al feeder y envía lotes. Devuelve las filas enviadas."""
        if self.feeder is None:
            return 0
        while True:
            try:
                frame, received = self._queue.get_nowait()
            except queue.Empty:
                break
            self.feeder.on_frame(frame, received)
        sent = 0
        for _ in range(MAX_BATCHES_PER_PUMP):
            n = self.feeder.flush()
            sent += n
            if n == 0:
                break
        return sent
