"""Métricas en vivo de una fuente WITS0: cadencia, tráfico y silencio. Dominio puro (reloj inyectable)."""
import time
from collections import deque
from statistics import median
from typing import Callable, Deque, Optional, Tuple

WINDOW_S = 10.0
SILENT_FACTOR = 3.0   # callada si pasan más de 3 cadencias habituales sin tramas…
SILENT_MIN_S = 5.0    # …y al menos 5 s


class StreamMetrics:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._frames: Deque[float] = deque()
        self._bytes: Deque[Tuple[float, int]] = deque()
        self._intervals: Deque[float] = deque(maxlen=20)
        self.frames = 0
        self.total_bytes = 0
        self._last: Optional[float] = None
        self._running = True

    def _trim(self, now: float) -> None:
        while self._frames and now - self._frames[0] > WINDOW_S:
            self._frames.popleft()
        while self._bytes and now - self._bytes[0][0] > WINDOW_S:
            self._bytes.popleft()

    def on_bytes(self, n: int) -> None:
        now = self._clock()
        self.total_bytes += n
        self._bytes.append((now, n))
        self._trim(now)

    def on_frame(self) -> None:
        now = self._clock()
        if self._last is not None:
            self._intervals.append(now - self._last)
        self._last = now
        self.frames += 1
        self._frames.append(now)
        self._trim(now)

    def stop(self) -> None:
        self._running = False

    def snapshot(self) -> dict:
        now = self._clock()
        self._trim(now)
        span = min(WINDOW_S, max(1.0, (now - self._frames[0]) if self._frames else WINDOW_S))
        age = round(now - self._last, 1) if self._last is not None else None
        typical = median(self._intervals) if self._intervals else None
        silent = bool(self._running and age is not None and typical is not None
                      and age > max(SILENT_MIN_S, SILENT_FACTOR * typical))
        return {"frames": self.frames, "bytes": self.total_bytes,
                "fps": len(self._frames) / span if self._frames else 0.0,
                "kbps": sum(n for _, n in self._bytes) / 1000.0 / span if self._bytes else 0.0,
                "last_age_s": age, "silent": silent,
                "typical_s": round(typical, 2) if typical is not None else None}
