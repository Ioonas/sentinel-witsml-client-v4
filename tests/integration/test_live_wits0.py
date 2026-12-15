"""
Extremo a extremo: simulador WITS0 por TCP → transporte → pipeline → DataStore.
Requiere las variables de tests/integration/test_live_datastore.py y WMLS_ALLOW_WRITES=1.
"""
import os
import socket
import threading
import time

import pytest

from features.channel_mapping.application.feeder import FeederTarget, LogFeeder
from features.channel_mapping.domain.mapping import ChannelMapping, MappingProfile
from features.wits0_ingestion.adapters.transports import TcpClientTransport
from features.wits0_ingestion.application.pipeline import Pipeline
from features.witsml_transmission.adapters.httpx_wmls_client import HttpxWmlsClient
from features.witsml_transmission.application.store_client import StoreClient
from features.witsml_transmission.domain import objects as o
from features.witsml_transmission.domain.models import ObjectType

URL, USER, PWD = (os.environ.get(k, "") for k in ("WMLS_URL", "WMLS_USER", "WMLS_PASS"))
pytestmark = pytest.mark.skipif(not (URL and USER and PWD and os.environ.get("WMLS_ALLOW_WRITES") == "1"),
                                reason="requiere credenciales y WMLS_ALLOW_WRITES=1")
TS = time.strftime("%Y%m%d%H%M%S")


def simulator(port_holder, frames, ready):
    srv = socket.socket()
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port_holder.append(srv.getsockname()[1])
    ready.set()
    conn, _ = srv.accept()
    for frame in frames:
        # Se envía en trozos pequeños para ejercitar el ensamblador.
        for i in range(0, len(frame), 7):
            conn.sendall(frame[i:i + 7])
        time.sleep(0.005)
    time.sleep(0.5)
    conn.close()
    srv.close()


def test_wits0_stream_reaches_the_datastore():
    w, b, log = f"SWC-TEST-W-WITS{TS}", f"SWC-TEST-B-WITS{TS}", f"SWC-TEST-L-WITS{TS}"
    with HttpxWmlsClient(URL, USER, PWD) as port:
        store = StoreClient(port)
        caps = store.load_capabilities()
        store.add(ObjectType.WELL, o.well_xml(w, "SWC WITS0"))
        store.add(ObjectType.WELLBORE, o.wellbore_xml(w, b, "SWC WITS0 wb", name_well="SWC WITS0"))
        try:
            profile = MappingProfile("Perforación", "depth", "0110", "DMEA", "m", [
                ChannelMapping("0113", "ROPA", "m/h"), ChannelMapping("0116", "WOBA", "Mgf", factor=0.001)])
            feeder = LogFeeder(port, profile, FeederTarget(w, b, log, "SWC WITS0 log", "SWC WITS0", "SWC WITS0 wb"),
                               caps.limits("WMLS_UpdateInStore", "log"))
            assert feeder.prepare() == "created"
            depths = [1000 + i * 0.5 for i in range(120)] + [1010.0]  # la última retrocede
            frames = [f"&&\r\n0110{d}\r\n0113{10 + i % 5}\r\n0116{12000 + i}\r\n!!\r\n".encode()
                      for i, d in enumerate(depths)]
            holder, ready = [], threading.Event()
            threading.Thread(target=simulator, args=(holder, frames, ready), daemon=True).start()
            ready.wait(2)
            pipeline = Pipeline(TcpClientTransport("127.0.0.1", holder[0], reconnect_seconds=60), feeder)
            pipeline.start()
            deadline = time.time() + 30
            while time.time() < deadline and feeder.stats.sent_rows + feeder.stats.out_of_order < len(depths):
                pipeline.pump()
                time.sleep(0.2)
            pipeline.stop()
            assert feeder.stats.sent_rows == 120 and feeder.stats.out_of_order == 1, feeder.stats
            assert feeder.stats.last_error == ""
            data, _ = store.read_log(w, b, log)
            assert data.mnemonics == ["DMEA", "ROPA", "WOBA"]
            assert len(data.rows) == 120
            assert float(data.rows[0][0]) == 1000 and float(data.rows[-1][0]) == 1059.5
            assert float(data.rows[0][2]) == 12.0  # 12000 × 0.001
        finally:
            store.delete(ObjectType.LOG, o.query_xml(ObjectType.LOG, w, b, log))
            store.delete(ObjectType.WELLBORE, o.query_xml(ObjectType.WELLBORE, w, uid=b))
            store.delete(ObjectType.WELL, o.query_xml(ObjectType.WELL, uid=w))
