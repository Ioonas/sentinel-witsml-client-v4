"""
Envío de tramas mapeadas a un log del DataStore.

prepare(): crea el log con las curvas del perfil si no existe; si existe, exige
que tenga esas curvas y continúa después de su último índice.
on_frame(): convierte una trama en fila y la encola en orden.
flush(): envía un lote con UpdateInStore respetando maxDataNodes y
maxDataPoints; si falla, el lote vuelve a la cola para el siguiente intento.
"""
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, List, Optional

from features.channel_mapping.domain.unit_check import mismatch_message
from features.channel_mapping.domain.mapping import (
    WITS_NULL_TEXT, MappingProfile, RowBatcher, _fmt, build_row, index_key,
)
from features.witsml_transmission.application.errors import WmlsError
from features.witsml_transmission.application.growing_service import GrowingService
from features.witsml_transmission.domain import objects as o
from features.witsml_transmission.domain.capabilities import DataObjectCap
from features.witsml_transmission.domain.models import ObjectType
from features.witsml_transmission.domain.readers import log_curves, log_range, object_ids
from features.witsml_transmission.ports.wmls_port import WmlsPort


MAX_PENDING_ROWS = 500_000  # por destino; al rebasarlo se descartan las filas más antiguas


@dataclass(frozen=True)
class FeederTarget:
    well_uid: str
    wellbore_uid: str
    log_uid: str
    log_name: str = ""
    name_well: str = ""
    name_wellbore: str = ""


@dataclass
class FeederStats:
    frames: int = 0
    sent_rows: int = 0
    batches: int = 0
    out_of_order: int = 0
    without_index: int = 0
    last_error: str = ""
    last_index: str = ""
    dropped: int = 0  # filas descartadas por rebasar la cola máxima
    out_of_range: int = 0  # valores fuera del rango válido de su canal (se enviaron como nulo)


class LogFeeder:
    def __init__(self, port: WmlsPort, profile: MappingProfile, target: FeederTarget,
                 limits: DataObjectCap, *, index_offset: float = 0.0, max_pending: int = MAX_PENDING_ROWS,
                 buffer=None, definition: Optional[MappingProfile] = None,
                 utc_offset_minutes: Optional[int] = None) -> None:
        self._port = port
        self.index_offset, self.max_pending = index_offset, max_pending
        # Zona horaria del pozo (minutos respecto de UTC); None = zona del equipo.
        self.utc_offset_minutes = utc_offset_minutes
        self._growing = GrowingService(port)
        self.profile, self.target, self.limits = profile, target, limits
        # Definición completa del perfil: el log se crea con todas sus curvas, no solo las seleccionadas.
        self.definition = definition if definition is not None else profile
        self.stats = FeederStats()
        self._batcher = buffer if buffer is not None else RowBatcher(profile.is_time)
        if buffer is not None:  # cola en disco: crece según haga falta; las alertas cuidan el volumen
            self.max_pending = 10 ** 12
            buffer.header_fn = self._header

    def _header(self):
        from features.transmission_queue.adapters.sqlite_spool import SegmentHeader
        t, p = self.target, self.profile
        return SegmentHeader(t.well_uid, t.wellbore_uid, t.log_uid, tuple(p.mnemonics()), tuple(p.units()))

    @property
    def buffer(self):
        return self._batcher

    def commit(self) -> int:
        return self._batcher.commit()

    @property
    def pending(self) -> int:
        return self._batcher.pending

    def _exists(self) -> bool:
        t = self.target
        r = self._port.get_from_store(ObjectType.LOG, o.query_xml(ObjectType.LOG, t.well_uid, t.wellbore_uid, t.log_uid),
                                      "returnElements=id-only")
        if not r.result.ok:
            raise WmlsError("WMLS_GetFromStore(log)", r.result.code, r.result.supp_msg)
        return t.log_uid in {i.uid for i in object_ids(r.xml_out, "log")}

    def prepare(self) -> str:
        problems = self.profile.errors()
        if problems:
            raise ValueError("El perfil de mapeo tiene errores: " + " ".join(problems))
        t, p = self.target, self.profile
        if not self._exists():
            d = self.definition
            curves = [o.Curve(d.index_mnemonic, d.index_unit, "date time" if d.is_time else "double"),
                      *[o.Curve(c.mnemonic, c.unit) for c in d.channels]]
            xml = o.log_xml(t.well_uid, t.wellbore_uid, t.log_uid, t.log_name or t.log_uid,
                            (d.index_mnemonic, d.index_unit), curves, [],
                            index_type=o.TIME_INDEX if d.is_time else o.DEPTH_INDEX,
                            name_well=t.name_well, name_wellbore=t.name_wellbore, null_value=WITS_NULL_TEXT)
            self._growing.create(ObjectType.LOG, t.well_uid, t.wellbore_uid, xml, t.log_uid)
            return "created"  # se conservan las filas que llegaron mientras se preparaba
        r = self._port.get_from_store(ObjectType.LOG, o.query_xml(ObjectType.LOG, t.well_uid, t.wellbore_uid, t.log_uid),
                                      "returnElements=header-only")
        if not r.result.ok:
            raise WmlsError("WMLS_GetFromStore(log)", r.result.code, r.result.supp_msg)
        existing = dict(log_curves(r.xml_out))
        missing = [m for m in p.mnemonics() if m not in existing]
        if missing:
            raise ValueError(f"El log {t.log_uid} no tiene las curvas {', '.join(missing)} del perfil. "
                             "Usa otro log o ajusta el perfil.")
        other = [(m, u, existing[m]) for m, u in zip(p.mnemonics(), p.units())
                 if existing.get(m) and u and existing[m] != u and (m != p.index_mnemonic or not p.is_time)]
        if other:  # antes de enviar: el DataStore rechazaría con -452 y otro servidor mezclaría unidades
            raise ValueError(mismatch_message(t.log_uid, other))
        end = log_range(r.xml_out).end
        if end and index_key(end, p.is_time) is None:
            # El log del servidor está indexado por la otra clase (p. ej. se cambió el perfil de tiempo a
            # profundidad y el destino sigue apuntando al log de antes).
            have, want = ("profundidad", "tiempo") if p.is_time else ("tiempo", "profundidad")
            raise ValueError(f"El log {t.log_uid} está indexado por {have} (termina en {end}) y el perfil "
                             f"«{p.name}» por {want}. Elige otro log para este destino o usa un perfil por {have}.")
        if end:
            self._batcher.resume_after(end)
        return "existing"

    def on_frame(self, frame: Dict[str, str], now_utc: datetime) -> Optional[str]:
        """Pasa la trama a la cola. Devuelve None si entró, o el motivo: "without_index" u "out_of_order"."""
        self.stats.frames += 1
        bad: List[str] = []
        row = build_row(self.profile, frame, now_utc, utc_offset_minutes=self.utc_offset_minutes,
                        out_of_range=bad)
        self.stats.out_of_range += len(bad)
        if row is None:
            self.stats.without_index += 1
            return "without_index"
        if self.index_offset and not self.profile.is_time:
            row[0] = _fmt(float(row[0]) + self.index_offset)
        if not self._batcher.add(row):
            self.stats.out_of_order += 1
            return "out_of_order"
        if self._batcher.pending > self.max_pending:
            self.stats.dropped += self._batcher.drop_oldest(self._batcher.pending - self.max_pending)
        return None

    def send_batch(self) -> int:
        """Envía un lote; ante cualquier fallo el lote vuelve a la cola y se propaga el error."""
        p, t = self.profile, self.target
        batch = self._batcher.take(self.limits.max_data_nodes or 0, self.limits.max_data_points or 0,
                                   len(p.mnemonics()))
        if not batch:
            return 0
        h = self._batcher.taken_header
        if h is not None:  # lote de la cola en disco: va con las curvas y el log con que se guardó
            xml = o.log_append_xml(h.well, h.wellbore, h.log, list(h.mnemonics), list(h.units), batch)
        else:
            xml = o.log_append_xml(t.well_uid, t.wellbore_uid, t.log_uid, p.mnemonics(), p.units(), batch)
        try:
            r = self._port.update_in_store(ObjectType.LOG, xml)
        except Exception:
            self._batcher.requeue(batch)  # red caída o timeout: nada se pierde
            raise
        if not r.result.ok:
            self._batcher.requeue(batch)
            raise WmlsError("WMLS_UpdateInStore(log)", r.result.code, r.result.supp_msg)
        self._batcher.ack()
        self.stats.sent_rows += len(batch)
        self.stats.batches += 1
        self.stats.last_error = ""
        self.stats.last_index = batch[-1][0]
        return len(batch)

    def flush(self) -> int:
        """Como send_batch, pero un rechazo WMLS queda en stats.last_error y devuelve 0."""
        try:
            return self.send_batch()
        except WmlsError as exc:
            self.stats.last_error = str(exc)
            return 0
