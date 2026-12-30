import time
from typing import List, Tuple, Optional


class TelemetryMetricsBuffer:
    """
    Gestor de estado volátil de telemetría:
    - Búfer circular de tramas crudas con marca temporal Epoch Unix.
    - Contadores acumulados de tramas, volumen en bytes y cálculo de cadencia (pkt/s).
    """
    def __init__(self, max_frames: int = 1500):
        self.max_frames = max_frames
        self.raw_frames_buffer: List[Tuple[int, str]] = []
        self.pkt_counter: int = 0
        self.bytes_counter: int = 0
        self.pkts_last_sec: int = 0

    def push_frame(self, raw_frame: str) -> None:
        self.pkt_counter += 1
        self.pkts_last_sec += 1
        self.bytes_counter += len(raw_frame)

        now_epoch = int(time.time())
        self.raw_frames_buffer.append((now_epoch, raw_frame))
        if len(self.raw_frames_buffer) > self.max_frames:
            self.raw_frames_buffer.pop(0)

    def consume_cadence_rate(self) -> float:
        rate = float(self.pkts_last_sec)
        self.pkts_last_sec = 0
        return rate

    def get_traffic_kb(self) -> float:
        return self.bytes_counter / 1024.0

    def get_buffer(self) -> List[Tuple[int, str]]:
        return list(self.raw_frames_buffer)

    def clear(self) -> None:
        self.raw_frames_buffer.clear()
        self.pkt_counter = 0
        self.bytes_counter = 0
        self.pkts_last_sec = 0