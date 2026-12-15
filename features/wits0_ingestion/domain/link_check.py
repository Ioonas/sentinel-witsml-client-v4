"""Informe de una prueba de enlace WITS0: qué llegó en unos segundos y qué hacer. Dominio puro."""
from dataclasses import dataclass, field
from typing import List, Sequence

from features.wits0_ingestion.domain.frames import FrameAssembler


@dataclass
class LinkReport:
    verdict: str            # "no_data" | "no_frames" | "ok"
    bytes: int
    frames: int
    codes: List[str] = field(default_factory=list)
    garbage_pct: float = 0.0
    message: str = ""


def link_report(chunks: Sequence[bytes], seconds: float) -> LinkReport:
    assembler = FrameAssembler()
    frames, codes = 0, []
    total = sum(len(c) for c in chunks)
    for chunk in chunks:
        for frame in assembler.feed(chunk):
            frames += 1
            codes += [c for c in frame if c not in codes]
    discarded = assembler.stats.discarded_bytes + len(getattr(assembler, "pending", b"") or b"")
    garbage = round(100.0 * min(discarded, total) / total, 1) if total else 0.0
    if total == 0:
        return LinkReport("no_data", 0, 0, message=(
            f"No llegó ningún dato en {seconds:g} s. Revisa que el equipo esté transmitiendo, la dirección y el "
            "puerto (o el cable y el puerto COM) y que ningún firewall bloquee la conexión."))
    if frames == 0:
        return LinkReport("no_frames", total, 0, garbage_pct=garbage, message=(
            f"Llegaron {total} bytes en {seconds:g} s, pero ninguna trama WITS0 (&& … !!). En puerto serie suele "
            "ser la velocidad o el formato (bits, paridad); en TCP/UDP, que el equipo no envía WITS nivel 0."))
    shown = ", ".join(sorted(codes)[:8]) + ("…" if len(codes) > 8 else "")
    return LinkReport("ok", total, frames, sorted(codes), garbage, (
        f"{frames} tramas en {seconds:g} s ({frames / seconds:.1f} por segundo) con {len(codes)} códigos: {shown}."
        + (f" {garbage:g} % de los bytes no formaban tramas." if garbage else "")))
