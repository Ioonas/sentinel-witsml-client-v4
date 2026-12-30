"""Flujo extremo a extremo con servidor simulado (FakeWmls, sin red): datagramas UDP → canalización → log.

Sin servidor real: el DataStore se sustituye por el doble en memoria, y se comprueba que las filas
llegan al log y que el destino las cuenta como enviadas.
"""
import socket
import time

from features.channel_mapping.application.feeder import FeederTarget, LogFeeder
from features.channel_mapping.domain.mapping import ChannelMapping, MappingProfile
from features.wits0_ingestion.adapters.transports import UdpTransport
from features.wits0_ingestion.application.pipeline import Pipeline
from features.witsml_transmission.application.store_client import StoreClient
from features.witsml_transmission.domain import objects as o
from features.witsml_transmission.domain.models import ObjectType
from tests.unit.fakes import FakeWmls


def _free_udp_port():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_udp_frames_reach_the_log_through_the_simulated_server():
    port = FakeWmls()
    store = StoreClient(port)
    caps = store.load_capabilities()
    w, b, log = "SIM-W", "SIM-B", "SIM-L"
    store.add(ObjectType.WELL, o.well_xml(w, "Pozo simulado"))
    store.add(ObjectType.WELLBORE, o.wellbore_xml(w, b, "wb simulado", name_well="Pozo simulado"))
    profile = MappingProfile("Perforación", "depth", "0110", "DMEA", "m",
                             [ChannelMapping("0113", "ROPA", "m/h")])
    feeder = LogFeeder(port, profile, FeederTarget(w, b, log, "log simulado", "Pozo simulado", "wb simulado"),
                       caps.limits("WMLS_UpdateInStore", "log"))
    assert feeder.prepare() == "created"

    udp_port = _free_udp_port()
    pipeline = Pipeline(UdpTransport("127.0.0.1", udp_port), feeder)
    pipeline.start()
    try:
        frames = [f"&&\r\n0110{1000 + i * 0.5}\r\n0113{10 + i % 5}\r\n!!\r\n".encode() for i in range(20)]
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as u:
            for frame in frames:
                u.sendto(frame, ("127.0.0.1", udp_port))
        deadline = time.time() + 15
        while time.time() < deadline and feeder.stats.sent_rows < len(frames):
            pipeline.pump()
            time.sleep(0.1)
    finally:
        pipeline.stop()
    assert feeder.stats.sent_rows == len(frames), feeder.stats
    assert feeder.stats.last_error == ""
    assert any(call[0] == "update" and call[1] == ObjectType.LOG for call in port.calls)
