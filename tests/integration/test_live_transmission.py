"""
Módulo Transmisión contra el DataStore real: un servidor del catálogo lista pozos,
crea un pozo y un wellbore SWC-TEST desde el controlador (como el selector) y se
limpian al terminar.
"""
import os
import time

import pytest

from features.wits0_ingestion.domain.destinations import ServerConfig
from features.witsml_transmission.adapters.httpx_wmls_client import HttpxWmlsClient
from features.witsml_transmission.application.store_client import StoreClient
from features.witsml_transmission.domain import objects as o
from features.witsml_transmission.domain.models import ObjectType

URL, USER, PWD = (os.environ.get(k, "") for k in ("WMLS_URL", "WMLS_USER", "WMLS_PASS"))
pytestmark = pytest.mark.skipif(not (URL and USER and PWD and os.environ.get("WMLS_ALLOW_WRITES") == "1"),
                                reason="requiere credenciales y WMLS_ALLOW_WRITES=1")
TS = time.strftime("%Y%m%d%H%M%S")


def test_catalog_server_browses_and_creates_in_the_datastore(tmp_path):
    from PySide6.QtWidgets import QApplication

    from features.wits0_ingestion.presentation.controller import Wits0Controller
    from features.witsml_transmission.presentation.witsml_controller import WitsmlController
    from shared.config_store import ConfigStore
    from shared.secret_store import MemorySecretStore

    app = QApplication.instance() or QApplication([])
    factory = lambda url, user, pwd: HttpxWmlsClient(url, user, pwd)  # noqa: E731
    ctrl = Wits0Controller(ConfigStore(tmp_path / "c.json"), WitsmlController(factory), port_factory=factory,
                           secrets=MemorySecretStore())
    server = ServerConfig("DataStore de pruebas", URL, USER)
    ctrl.put_server(server)
    ctrl.set_password(server, PWD, remember=False)

    def call(fn, *args):
        got = []
        fn(*args, got.append)
        deadline = time.time() + 30
        while not got and time.time() < deadline:
            app.processEvents()
            ctrl.wait(50)
        assert got, "sin respuesta del servidor"
        return got[0]

    w, b = f"SWC-TEST-W-TX{TS}", f"SWC-TEST-B-TX{TS}"
    try:
        assert call(ctrl.create_well, server.name, w, "SWC transmisión") is True
        assert call(ctrl.create_wellbore, server.name, w, b, "SWC transmisión wb", "SWC transmisión") is True
        wells = call(ctrl.browse, server.name, "well", ())
        assert (w, "SWC transmisión") in wells
        assert call(ctrl.browse, server.name, "wellbore", (w,)) == [(b, "SWC transmisión wb")]
        assert call(ctrl.browse, server.name, "log", (w, b)) == []
    finally:
        with HttpxWmlsClient(URL, USER, PWD) as port:
            store = StoreClient(port)
            store.delete(ObjectType.WELLBORE, o.query_xml(ObjectType.WELLBORE, w, uid=b))
            store.delete(ObjectType.WELL, o.query_xml(ObjectType.WELL, uid=w))
