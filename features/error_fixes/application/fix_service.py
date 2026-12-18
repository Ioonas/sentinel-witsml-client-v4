"""
Ejecuta las correcciones que el operador confirmó: reenviar un XML corregido al
servidor de origen, crear el padre que falta, agregar curvas a un log y corregir el
lote rechazado de la cola. Todo en segundo plano; los envíos pasan por el puerto
auditado, así que quedan en Auditoría.
"""
import re
from dataclasses import replace
from typing import Callable, List, Optional

from features.error_fixes.domain.diagnose import ErrorContext, diagnose_rows, fix_rows, missing_curves
from features.witsml_transmission.application.store_client import StoreClient
from features.channel_mapping.domain.conversion import can_convert
from features.channel_mapping.domain.mapping import WITS_NULL_TEXT, convert_rows, for_destination
from features.channel_mapping.domain.unit_check import unit_mismatches
from features.witsml_transmission.domain import objects as o
from features.witsml_transmission.domain.models import ObjectType
from shared.timefmt import local_offset

_CODE = re.compile(r"c[oó]digo (-?\d+)")


def code_of(message: str) -> int:
    m = _CODE.search(message or "")
    return int(m.group(1)) if m else 0


class FixService:
    def __init__(self, controller) -> None:
        self.c = controller

    # ---- servidor del error -------------------------------------------------------

    def server_for_url(self, url: str) -> Optional[str]:
        """Nombre del servidor ("" = panel) con el que se puede reenviar a esa URL; None si no hay cuenta."""
        if url and self.c.wmls.url == url:
            return ""
        entry = next((s for s in self.c.servers if s.url == url), None)
        return entry.name if entry else None

    def _port(self, url: str):
        server = self.server_for_url(url)
        if server is None:
            raise ValueError("No hay una cuenta para ese servidor: conecta el panel Servidor WMLS a esa URL o agrégalo "
                             "en Configuración › Servidores de destino.")
        return self.c._browse_port(server)

    # ---- reenvío ------------------------------------------------------------------

    def resend(self, url: str, operation: str, object_type: str, xml_batches: List[str], options_in: str,
               done: Callable[[object], None]) -> None:
        """Envía cada lote en orden; done recibe (código, mensaje) del último, o el error como texto."""
        def work():
            port = self._port(url)
            fn = {"AddToStore": port.add_to_store, "UpdateInStore": port.update_in_store,
                  "DeleteFromStore": port.delete_from_store}[operation]
            result = None
            for xml in xml_batches:
                r = fn(ObjectType(object_type), xml, options_in)
                result = (r.result.code, r.result.supp_msg)
                if r.result.code <= 0:
                    break
            return result
        self.c._background(work, done)

    def create_parents(self, url: str, ctx: ErrorContext, done: Callable[[object], None]) -> None:
        """Crea el pozo y/o wellbore del XML que no existan (UID como nombre si no hay otro)."""
        from lxml import etree
        root = etree.fromstring(ctx.xml_in.encode("utf-8"))
        obj = next(iter(root))
        well, wellbore = obj.get("uidWell") or (obj.get("uid") if ctx.object_type == "wellbore" else ""), \
            obj.get("uidWellbore") or ""
        if ctx.object_type == "wellbore":
            well, wellbore = obj.get("uidWell"), ""

        def work():
            store = StoreClient(self._port(url))
            created = []
            if well and well not in {i.uid for i in store.list_ids(ObjectType.WELL)}:
                store.add(ObjectType.WELL, o.well_xml(well, well, time_zone=local_offset()))
                created.append(f"pozo {well}")
            if wellbore and wellbore not in {i.uid for i in store.list_ids(ObjectType.WELLBORE, well)}:
                store.add(ObjectType.WELLBORE, o.wellbore_xml(well, wellbore, wellbore, name_well=well))
                created.append(f"wellbore {wellbore}")
            return created
        self.c._background(work, done)

    # ---- cola: lote rechazado ------------------------------------------------------

    def _sender(self, source: str, dest: str):
        sender = self.c._sender_of(source, dest)
        if sender is None:
            raise ValueError("La fuente no está recibiendo.")
        return sender

    def rejected_batch(self, source: str, dest: str):
        """(diagnóstico, filas, mnemónicos) del lote rechazado del destino."""
        sender = self._sender(source, dest)
        buffer = sender.feeder.buffer
        ids = buffer._next_ids()
        segments = [s for s in buffer.store.scan(buffer.dest_key) if s.id in ids]
        rows = [r for s in segments for r in s.rows]
        mnemonics = list(segments[0].header.mnemonics) if segments else sender.feeder.profile.mnemonics()
        return diagnose_rows(code_of(sender.message), sender.message, mnemonics, rows), rows, mnemonics

    def use_log_units(self, source: str, dest: str) -> str:
        """
        El destino envía en las unidades de su log las curvas que el servidor reportó: lo guarda como unidad
        propia del destino, aplica la conversión al envío en curso, convierte lo que espera en la cola y
        reintenta. Solo entre unidades de la misma magnitud.
        """
        sender = self._sender(source, dest)
        mismatches = unit_mismatches(sender.message)
        if not mismatches or not all(can_convert(sent, logu) for _, sent, logu in mismatches):
            raise ValueError("No hay unidades compatibles que corregir en este rechazo.")
        new_units = {m: logu for m, _, logu in mismatches}
        cfg = self.c.source(source)
        dests = [replace(d, units={**d.units, **new_units}) if d.name == dest else d for d in cfg.destinations]
        self.c._update_source(source, destinations=dests)
        sender.feeder.commit()  # lo armado con las unidades viejas pasa a la cola con su encabezado viejo
        sender.destination = next(d for d in dests if d.name == dest)
        sender.feeder.profile = for_destination(sender.feeder.profile, new_units)
        buffer = sender.feeder.buffer
        converted = 0
        if buffer is not None and hasattr(buffer, "store"):
            for seg in buffer.store.scan(buffer.dest_key):
                units = dict(zip(seg.header.mnemonics, seg.header.units))
                changes = {m: (units[m], u) for m, u in new_units.items() if m in units and units[m] != u}
                if not changes:
                    continue
                rows = convert_rows(seg.rows, seg.header.mnemonics, changes)
                header = replace(seg.header, units=tuple(new_units.get(m, units[m]) for m in seg.header.mnemonics))
                buffer.store.replace_rows(seg.id, rows, header=header)
                converted += len(rows)
        self.c.retry_destination(source, dest)
        names = ", ".join(f"{m} en {u}" for m, u in new_units.items())
        return f"«{dest}» envía {names}; {converted} filas de la cola convertidas."

    def fix_rejected(self, source: str, dest: str, fix_id: str) -> str:
        """Corrige en disco las filas del lote rechazado y reintenta. Devuelve el resumen."""
        if fix_id == "use_log_units":
            return self.use_log_units(source, dest)
        sender = self._sender(source, dest)
        buffer = sender.feeder.buffer
        ids = buffer._next_ids()
        segments = [s for s in buffer.store.scan(buffer.dest_key) if s.id in ids]
        if not segments:
            raise ValueError("No hay un lote rechazado en la cola.")
        rows = [r for s in segments for r in s.rows]
        new, summary = fix_rows(fix_id, rows, list(segments[0].header.mnemonics))
        buffer.store.replace_rows(segments[0].id, new)
        buffer.store.delete([s.id for s in segments[1:]])
        buffer._stored += len(new) - len(rows)
        buffer._failed_ids = [segments[0].id] if new else []
        self.c.retry_destination(source, dest)
        return summary

    def add_missing_curves(self, source: str, dest: str, done: Callable[[object], None]) -> None:
        """Agrega al log del destino las curvas del perfil que le faltan y reintenta."""
        sender = self._sender(source, dest)
        names = missing_curves(sender.message)
        profile, t = sender.feeder.profile, sender.feeder.target
        units = dict(zip(profile.mnemonics(), profile.units()))
        curves = [o.Curve(m, units.get(m, "")) for m in names]
        port = sender.feeder._port

        def work():
            if not curves:
                raise ValueError("No se encontraron curvas faltantes en el mensaje.")
            StoreClient(port).update(ObjectType.LOG, o.log_add_curves_xml(t.well_uid, t.wellbore_uid, t.log_uid,
                                                                          curves, null_value=WITS_NULL_TEXT))
            return names

        def finished(result) -> None:
            if isinstance(result, list):
                sender._prepared = False  # vuelve a preparar el log (ahora con las curvas)
                self.c.retry_destination(source, dest)
            done(result)
        self.c._background(work, finished)

    # ---- cuarentena ------------------------------------------------------------------

    def requeue(self, source: str, dest_name: str, seg_id: int, rows) -> None:
        """Reintegra a la cola un lote de cuarentena y avisa al emisor en marcha para que lo envíe."""
        cfg = self.c.source(source)
        dest = next((d for d in (cfg.destinations if cfg else []) if d.name == dest_name), None)
        self.c.spool.requeue(seg_id, rows)
        sender = self.c._sender_of(source, dest_name)
        if sender is not None and dest is not None:
            buffer = sender.feeder.buffer
            buffer._stored = self.c.spool.summary(self.c.queue_key(source, dest)).rows  # lo que hay en disco
            self.c.retry_destination(source, dest_name)
        self.c._audit_queue("QueueRequeued", f"{len(rows)} filas reintegradas desde la cuarentena",
                            f"{source} › {dest_name}", 1)

    def quarantined(self, source: str, dest_name: str):
        cfg = self.c.source(source)
        dest = next((d for d in (cfg.destinations if cfg else []) if d.name == dest_name), None)
        if dest is None or self.c.spool is None:
            return []
        return self.c.spool.quarantined(self.c.queue_key(source, dest))
