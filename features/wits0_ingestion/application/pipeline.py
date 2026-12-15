"""
Une una fuente WITS0 con su envío al DataStore.

El hilo del transporte solo ensambla tramas y las encola: nunca espera a la
red. `dispatch()` reparte las tramas a todos los destinos (cada uno con su cola)
y el controlador hace enviar a cada destino en su propio trabajo.
"""
import queue
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional

from features.channel_mapping.application.feeder import LogFeeder
from features.wits0_ingestion.application.fanout import DestinationSender
from features.wits0_ingestion.domain.destinations import Destination
from features.wits0_ingestion.domain.frames import FrameAssembler



class Pipeline:
    def __init__(self, transport, senders=None, *,
                 on_raw: Callable[[bytes], None] = lambda b: None,
                 on_frame: Callable[[Dict[str, str]], None] = lambda f: None,
                 on_status: Callable[[str, str], None] = lambda s, d: None) -> None:
        if isinstance(senders, LogFeeder):  # un solo log: destino «Principal»
            senders = [DestinationSender(Destination("Principal", log=senders.target.log_uid), senders, prepared=True)]
        self.transport = transport
        self.senders: List[DestinationSender] = list(senders or [])
        self.assembler = FrameAssembler()
        self._queue: "queue.Queue[tuple]" = queue.Queue()
        self._on_raw, self._on_frame, self._on_status = on_raw, on_frame, on_status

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

    def _bytes(self, chunk: bytes) -> None:  # hilo del transporte
        self._on_raw(chunk)
        for frame in self.assembler.feed(chunk):
            if self.senders:
                self._queue.put((frame, datetime.now(timezone.utc)))
            self._on_frame(frame)

    def dispatch(self) -> int:
        """Reparte las tramas encoladas a todos los destinos. Devuelve cuántas tramas repartió."""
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
