"""
Explorador del Servidor WMLS contra el DataStore real: crea un pozo, wellbore y log
SWC-TEST, recorre sus carpetas con returnElements=requested (nombre, rango y último
cambio), descarga el log a CSV y borra todo al terminar.
"""
import csv
import os
import time

import pytest

from features.witsml_transmission.adapters.httpx_wmls_client import HttpxWmlsClient
from features.witsml_transmission.application.store_client import StoreClient
from features.witsml_transmission.domain import objects as o
from features.witsml_transmission.domain.models import ObjectType
from features.witsml_transmission.domain.readers import ObjectId

URL, USER, PWD = (os.environ.get(k, "") for k in ("WMLS_URL", "WMLS_USER", "WMLS_PASS"))
pytestmark = pytest.mark.skipif(not (URL and USER and PWD and os.environ.get("WMLS_ALLOW_WRITES") == "1"),
                                reason="requiere credenciales y WMLS_ALLOW_WRITES=1")
TS = time.strftime("%Y%m%d%H%M%S")
W, B, L = (f"SWC-TEST-EX-{k}-{TS}" for k in ("W", "B", "L"))


def test_explorer_folders_and_download(tmp_path):
    from PySide6.QtWidgets import QApplication

    from features.witsml_transmission.presentation.witsml_controller import WitsmlController

    app = QApplication.instance() or QApplication([])
    client = StoreClient(HttpxWmlsClient(URL, USER, PWD))
    created = []
    try:
        client.add(ObjectType.WELL, o.well_xml(W, "SWC explorador"))
        created.append((ObjectType.WELL, o.query_xml(ObjectType.WELL, uid=W)))
        client.add(ObjectType.WELLBORE, o.wellbore_xml(W, B, "SWC agujero", name_well="SWC explorador"))
        created.append((ObjectType.WELLBORE, o.query_xml(ObjectType.WELLBORE, W, uid=B)))
        rows = [[str(100 + i), str(10 + i)] for i in range(12)]
        client.add(ObjectType.LOG, o.log_xml(W, B, L, "SWC log explorador", ("MD", "m"),
                                             [("MD", "m"), ("ROP", "m/h")], rows))
        created.append((ObjectType.LOG, o.query_xml(ObjectType.LOG, W, B, L)))

        ctrl = WitsmlController(lambda u, n, p: HttpxWmlsClient(u, n, p))
        got, saved = {}, []
        ctrl.folder_loaded.connect(lambda key, items: got.__setitem__(tuple(key), list(items)))
        ctrl.saved.connect(saved.append)
        ctrl.connect_to(URL, USER, PWD)

        def wait(pred):
            deadline = time.time() + 40
            while not pred() and time.time() < deadline:
                app.processEvents()
                ctrl.wait(50)
            assert pred(), "sin respuesta del servidor"

        wait(lambda: ctrl.is_connected)
        ctrl.load_folder(("well", W))
        wait(lambda: ("well", W) in got)
        assert [r.uid for r in got[("well", W)]] == [B]
        ctrl.load_folder(("group", "log", W, B))
        wait(lambda: ("group", "log", W, B) in got)
        (log,) = got[("group", "log", W, B)]
        assert log.name == "SWC log explorador" and "100" in log.range_text and "111" in log.range_text
        assert log.last_change and log.parent_names[0] == (W, "SWC explorador")

        path = tmp_path / "log.csv"
        ctrl.download(ObjectId("log", L, log.name, W, B), str(path))
        wait(lambda: any(s.startswith("Descargado") for s in saved))
        table = list(csv.reader(path.open(encoding="utf-8")))
        assert table[0] == ["MD", "ROP"] and table[1] == ["m", "m/h"] and len(table) == 2 + 12
    finally:
        for object_type, query in reversed(created):
            try:
                client.delete(object_type, query)
            except Exception:  # noqa: BLE001 — la verificación de restos lo detecta
                pass
