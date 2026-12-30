"""
Tramas WITS nivel 0. Dominio puro.

Formato: una línea "&&", líneas "RRIIvalor" (RR registro, II ítem; código de
4 dígitos) y una línea "!!". El ensamblador recibe bytes en trozos de
cualquier tamaño (TCP, UDP o serie) y devuelve tramas completas.
"""
from dataclasses import dataclass, field
from typing import Dict, List, Tuple

FRAME_START = "&&"
FRAME_END = "!!"
MAX_DUPLICATE_LOG = 100  # el contador sigue creciendo; el texto de los avisos no


def parse_frame_report(text: str) -> Tuple[Dict[str, str], Dict[str, List[str]]]:
    """
    Devuelve ({código: valor}, {código repetido: valores en orden}).
    Un código repetido en la trama no tiene valor fiable: se descarta del resultado y se reporta.
    """
    seen: Dict[str, List[str]] = {}
    for line in text.replace(FRAME_START, "\n").replace(FRAME_END, "\n").splitlines():
        line = line.strip()
        code, value = line[:4], line[4:].strip()
        if len(code) == 4 and code.isdigit() and value:
            seen.setdefault(code, []).append(value)
    repeated = {code: values for code, values in seen.items() if len(values) > 1}
    data = {code: values[0] for code, values in seen.items() if len(values) == 1}
    return data, repeated


def parse_frame(text: str) -> Dict[str, str]:
    """{código de 4 dígitos: valor}. Los códigos repetidos se descartan (ver parse_frame_report)."""
    return parse_frame_report(text)[0]


@dataclass
class AssemblerStats:
    frames: int = 0
    discarded_bytes: int = 0
    overflows: int = 0
    duplicate_codes: int = 0
    duplicate_log: List[str] = field(default_factory=list)


class FrameAssembler:
    def __init__(self, max_frame_bytes: int = 64 * 1024) -> None:
        self.pending = ""
        self.max_frame_bytes = max_frame_bytes
        self.stats = AssemblerStats()
        self._warnings: List[str] = []  # avisos de esta tanda; el pipeline los retira con drain_warnings()

    def drain_warnings(self) -> List[str]:
        """Avisos generados desde la última llamada (uno por código repetido y trama)."""
        out, self._warnings = self._warnings, []
        return out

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
            data, repeated = parse_frame_report(body)
            for code in sorted(repeated):
                self.stats.duplicate_codes += 1
                message = f"código {code} repetido en la trama; descartado"
                self._warnings.append(message)
                if len(self.stats.duplicate_log) < MAX_DUPLICATE_LOG:
                    self.stats.duplicate_log.append(message)
            if data:
                frames.append((data, body))
                self.stats.frames += 1
        if len(self.pending) > self.max_frame_bytes:
            # Sin "!!" a la vista: se descarta lo acumulado para no crecer sin límite.
            self.stats.overflows += 1
            self.stats.discarded_bytes += len(self.pending)
            self.pending = ""
        return frames
