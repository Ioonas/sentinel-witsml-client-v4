"""
Tramas WITS nivel 0. Dominio puro.

Formato: una línea "&&", líneas "RRIIvalor" (RR registro, II ítem; código de
4 dígitos) y una línea "!!". El ensamblador recibe bytes en trozos de
cualquier tamaño (TCP, UDP o serie) y devuelve tramas completas.
"""
from dataclasses import dataclass
from typing import Dict, List, Tuple

FRAME_START = "&&"
FRAME_END = "!!"


def parse_frame(text: str) -> Dict[str, str]:
    """{código de 4 dígitos: valor}. Si un código se repite, gana el último."""
    data: Dict[str, str] = {}
    for line in text.replace(FRAME_START, "\n").replace(FRAME_END, "\n").splitlines():
        line = line.strip()
        code, value = line[:4], line[4:].strip()
        if len(code) == 4 and code.isdigit() and value:
            data[code] = value
    return data


@dataclass
class AssemblerStats:
    frames: int = 0
    discarded_bytes: int = 0
    overflows: int = 0


class FrameAssembler:
    def __init__(self, max_frame_bytes: int = 64 * 1024) -> None:
        self.pending = ""
        self.max_frame_bytes = max_frame_bytes
        self.stats = AssemblerStats()

    def feed(self, chunk: bytes) -> List[Dict[str, str]]:
        return [frame for frame, _ in self.feed_with_raw(chunk)]

    def feed_with_raw(self, chunk: bytes) -> List[Tuple[Dict[str, str], str]]:
        """Como feed(), con el texto de cada trama tal como llegó (entre && y !!)."""
        # latin-1 nunca falla al decodificar: un byte corrupto no detiene la ingesta.
        self.pending += chunk.decode("latin-1")
        frames: List[Tuple[Dict[str, str], str]] = []
        while True:
            start = self.pending.find(FRAME_START)
            if start < 0:
                # Se conserva un '&' final por si es la mitad de "&&".
                keep = 1 if self.pending.endswith("&") else 0
                self.stats.discarded_bytes += len(self.pending) - keep
                self.pending = self.pending[len(self.pending) - keep:]
                break
            if start > 0:
                self.stats.discarded_bytes += start
                self.pending = self.pending[start:]
            end = self.pending.find(FRAME_END, len(FRAME_START))
            if end < 0:
                break
            body = self.pending[len(FRAME_START):end]
            self.pending = self.pending[end + len(FRAME_END):]
            data = parse_frame(body)
            if data:
                frames.append((data, body))
                self.stats.frames += 1
        if len(self.pending) > self.max_frame_bytes:
            # Sin "!!" a la vista: se descarta lo acumulado para no crecer sin límite.
            self.stats.overflows += 1
            self.stats.discarded_bytes += len(self.pending)
            self.pending = ""
        return frames
