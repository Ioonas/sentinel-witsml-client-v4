"""
Cola en disco contra el DataStore real: red caída, reinicio de la app, respuesta
perdida (el servidor ya tenía parte) y un rechazo -1056 apartado a cuarentena.
Crea objetos SWC-TEST y los borra al terminar.
"""
import os
import time
from datetime import datetime, timezone

import httpx
import pytest

from features.channel_mapping.application.feeder import FeederTarget, LogFeeder
from features.channel_mapping.domain.mapping import ChannelMapping, MappingProfile
from features.transmission_queue.adapters.sqlite_spool import SegmentHeader, SpoolStore
from features.transmission_queue.application.spool_buffer import SpoolBuffer
from features.wits0_ingestion.application.fanout import DATA_ERROR, DestinationSender
from features.wits0_ingestion.domain.destinations import Destination
from features.witsml_transmission.adapters.httpx_wmls_client import HttpxWmlsClient
from features.witsml_transmission.application.store_client import StoreClient
from features.witsml_transmission.domain import objects as o
from features.witsml_transmission.domain.models import ObjectType

URL, USER, PWD = (os.environ.get(k, "") for k in ("WMLS_URL", "WMLS_USER", "WMLS_PASS"))
pytestmark = pytest.mark.skipif(not (URL and USER and PWD and os.environ.get("WMLS_ALLOW_WRITES") == "1"),
                                reason="requiere credenciales y WMLS_ALLOW_WRITES=1")
TS = time.strftime("%Y%m%d%H%M%S")
NOW = datetime(2026, 12, 15, tzinfo=timezone.utc)
PROFILE = MappingProfile("cola", "depth", "0110", "DMEA", "m", [ChannelMapping("0113", "ROPA", "m/h")])


class Flaky:
    """El puerto real, con un interruptor de «red caída» para las escrituras de datos."""

    def __init__(self, inner):
        self.inner, self.down = inner, False

    def update_in_store(self, *a, **k):
        if self.down:
            raise httpx.ConnectError("red caída (simulada)")
        return self.inner.update_in_store(*a, **k)

    def __getattr__(self, name):
        return getattr(self.inner, name)


def sender(port, store, target, caps):
    buffer = SpoolBuffer(store, "vivo|A", time_index=False)
    feeder = LogFeeder(port, PROFILE, target, caps.limits("WMLS_UpdateInStore", "log"), buffer=buffer)
    return buffer, DestinationSender(Destination("A", well=target.well_uid, wellbore=target.wellbore_uid,
                                                  log=target.log_uid), feeder)


def frame(d):
    return {"0110": f"{d}", "0113": "7"}


def test_queue_survives_outage_restart_lost_response_and_rejection(tmp_path):
    w, b, log = f"SWC-TEST-W-Q{TS}", f"SWC-TEST-B-Q{TS}", f"SWC-TEST-L-Q{TS}"
    target = FeederTarget(w, b, log, "SWC cola", "SWC cola", "SWC cola wb")
    with HttpxWmlsClient(URL, USER, PWD) as real:
        client = StoreClient(real)
        caps = client.load_capabilities()
        client.add(ObjectType.WELL, o.well_xml(w, "SWC cola"))
        client.add(ObjectType.WELLBORE, o.wellbore_xml(w, b, "SWC cola wb", name_well="SWC cola"))
        try:
            port = Flaky(real)
            store = SpoolStore(tmp_path / "cola.db")
            _, s = sender(port, store, target, caps)
            s.send_once()                          # crea el log (vacío)
            port.down = True
            for turn in range(3):                  # 3 turnos de 20 filas con la red caída
                for d in range(1 + turn * 20, 21 + turn * 20):
                    s.on_frame(frame(d), NOW)
                s.send_once()
                s.persist()
            assert store.summary("vivo|A").rows == 60
            store.close()

            # Respuesta perdida: el servidor ya recibió 1–20 aunque la cola no se enteró.
            real.update_in_store(ObjectType.LOG, o.log_append_xml(
                w, b, log, ["DMEA", "ROPA"], ["m", "m/h"], [[str(d), "7"] for d in range(1, 21)]))

            # La app se vuelve a abrir: cola nueva sobre el mismo archivo, red de vuelta.
            store = SpoolStore(tmp_path / "cola.db")
            buffer, s = sender(Flaky(real), store, target, caps)
            assert buffer.pending == 60
            while buffer.pending:
                assert s.send_once() >= 0 and s.state != DATA_ERROR, s.message
            data, _ = client.read_log(w, b, log)
            assert [float(r[0]) for r in data.rows] == [float(d) for d in range(1, 61)]  # sin duplicados ni huecos

            # Un segmento fuera de orden (cola dañada) provoca -1056: se aparta y lo posterior llega.
            store.append("vivo|A", SegmentHeader(w, b, log, ("DMEA", "ROPA"), ("m", "m/h")),
                         [["70", "7"], ["65", "7"]])
            buffer, s = sender(Flaky(real), store, target, caps)
            s.send_once()
            assert s.state == DATA_ERROR and "-1056" in s.message
            assert s.set_aside() == 2
            s.on_frame(frame(80), NOW)
            s.send_once()
            data, _ = client.read_log(w, b, log)
            assert float(data.rows[-1][0]) == 80 and len(data.rows) == 61
            assert store.summary("vivo|A").quarantined_rows == 2
        finally:
            client.delete(ObjectType.LOG, o.query_xml(ObjectType.LOG, w, b, log))
            client.delete(ObjectType.WELLBORE, o.query_xml(ObjectType.WELLBORE, w, uid=b))
            client.delete(ObjectType.WELL, o.query_xml(ObjectType.WELL, uid=w))
