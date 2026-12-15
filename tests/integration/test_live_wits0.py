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


def test_three_destinations_in_parallel_against_the_datastore(tmp_path):
    """Panel + otro servidor (subconjunto y desplazamiento) + cuenta inexistente que se detiene sin reintentar."""
    from PySide6.QtWidgets import QApplication

    from features.channel_mapping.domain.mapping import TimeSource  # noqa: F401
    from features.wits0_ingestion.domain.destinations import Destination
    from features.wits0_ingestion.domain.sources import SourceConfig, TransportKind
    from features.wits0_ingestion.presentation.controller import Wits0Controller
    from features.witsml_transmission.presentation.witsml_controller import WitsmlController
    from shared.config_store import ConfigStore
    from shared.secret_store import MemorySecretStore

    app = QApplication.instance() or QApplication([])
    w, b = f"SWC-TEST-W-MD{TS}", f"SWC-TEST-B-MD{TS}"
    logs = [f"SWC-TEST-L-MD1-{TS}", f"SWC-TEST-L-MD2-{TS}"]
    factory = lambda url, user, pwd: HttpxWmlsClient(url, user, pwd)  # noqa: E731
    with HttpxWmlsClient(URL, USER, PWD) as admin:
        store = StoreClient(admin)
        store.add(ObjectType.WELL, o.well_xml(w, "SWC varios destinos"))
        store.add(ObjectType.WELLBORE, o.wellbore_xml(w, b, "SWC wb", name_well="SWC varios destinos"))
        wmls = WitsmlController(factory)
        ctrl = Wits0Controller(ConfigStore(tmp_path / "c.json"), wmls, port_factory=factory,
                               secrets=MemorySecretStore())
        try:
            wmls.connect_to(URL, USER, PWD)
            wmls.wait()
            app.processEvents()
            ctrl.put_profile(MappingProfile("Perforación", "depth", "0110", "DMEA", "m", [
                ChannelMapping("0113", "ROPA", "m/h"), ChannelMapping("0116", "WOBA", "Mgf", factor=0.001)]))
            principal = Destination("Principal", True, well=w, wellbore=b, log=logs[0], log_name="SWC principal")
            respaldo = Destination("Respaldo", False, url=URL, user=USER, well=w, wellbore=b, log=logs[1],
                                   log_name="SWC respaldo", channels=["ROPA"], depth_offset=0.25)
            intruso = Destination("Sin cuenta", False, url=URL, user="swc-test-cuenta-inexistente", well=w,
                                  wellbore=b, log=f"SWC-TEST-L-MD3-{TS}")
            ctrl.set_password(respaldo, PWD, remember=False)
            ctrl.set_password(intruso, "incorrecta-a-proposito", remember=False)
            holder, ready = [], threading.Event()
            frames = [f"&&\r\n0110{1000 + i}\r\n0113{10 + i % 5}\r\n0116{12000 + i}\r\n!!\r\n".encode()
                      for i in range(40)]
            threading.Thread(target=simulator, args=(holder, frames, ready), daemon=True).start()
            ready.wait(2)
            ctrl.save_source(SourceConfig("Sim", TransportKind.TCP_CLIENT, host="127.0.0.1", port=holder[0],
                                          profile_name="Perforación", destinations=[principal, respaldo, intruso]))
            states = []
            ctrl.send_state.connect(lambda n, s: states.append(s))
            ctrl.start("Sim")
            deadline = time.time() + 40
            while time.time() < deadline:
                ctrl.pump_all()
                ctrl.wait()
                app.processEvents()
                last = {d["name"]: d for d in (states[-1]["destinations"] if states else [])}
                if last and last["Principal"]["sent_rows"] == 40 and last["Respaldo"]["sent_rows"] == 40:
                    break
                time.sleep(0.3)
            ctrl.stop("Sim")
            ctrl.wait()
            app.processEvents()
            last = {d["name"]: d for d in states[-1]["destinations"]}
            assert last["Principal"]["sent_rows"] == 40 and last["Respaldo"]["sent_rows"] == 40, last
            assert last["Sin cuenta"]["state"] == "auth" and last["Sin cuenta"]["errors"] == 1, last["Sin cuenta"]
            full, _ = store.read_log(w, b, logs[0])
            assert full.mnemonics == ["DMEA", "ROPA", "WOBA"] and len(full.rows) == 40
            subset, _ = store.read_log(w, b, logs[1])
            assert subset.mnemonics == ["DMEA", "ROPA"] and float(subset.rows[0][0]) == 1000.25
        finally:
            ctrl.stop_all()
            ctrl.wait()
            wmls.disconnect()
            for log in logs:
                store.delete(ObjectType.LOG, o.query_xml(ObjectType.LOG, w, b, log))
            store.delete(ObjectType.WELLBORE, o.query_xml(ObjectType.WELLBORE, w, uid=b))
            store.delete(ObjectType.WELL, o.query_xml(ObjectType.WELL, uid=w))
