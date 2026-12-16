"""
Corrección de errores contra el DataStore real: un log creado al momento desde el
catálogo, el estado en línea del servidor, un -1056 auditado con su XML y la
corrección «ordenar filas» reenviada y aceptada. Objetos SWC-TEST, limpiados al final.
"""
import os
import re
import time

import pytest

from features.wits0_ingestion.domain.destinations import Destination, ServerConfig
from features.wits0_ingestion.domain.sources import SourceConfig, TransportKind
from features.witsml_transmission.adapters.httpx_wmls_client import HttpxWmlsClient
from features.witsml_transmission.application.store_client import StoreClient
from features.witsml_transmission.domain import objects as o
from features.witsml_transmission.domain.models import ObjectType

URL, USER, PWD = (os.environ.get(k, "") for k in ("WMLS_URL", "WMLS_USER", "WMLS_PASS"))
pytestmark = pytest.mark.skipif(not (URL and USER and PWD and os.environ.get("WMLS_ALLOW_WRITES") == "1"),
                                reason="requiere credenciales y WMLS_ALLOW_WRITES=1")
TS = time.strftime("%Y%m%d%H%M%S")


def test_log_now_health_and_fix_cycle(tmp_path):
    from PySide6.QtWidgets import QApplication

    from features.audit.adapters.audit_log import AuditLog
    from features.audit.adapters.audit_xml_store import AuditXmlStore
    from features.audit.adapters.auditing_port import AuditingWmlsPort
    from features.channel_mapping.presentation.mapping_panel import MappingPanel
    from features.error_fixes.application.fix_service import FixService
    from features.error_fixes.domain.diagnose import ErrorContext, apply_fix, diagnose
    from features.wits0_ingestion.presentation.controller import Wits0Controller
    from features.witsml_transmission.presentation.witsml_controller import WitsmlController
    from shared.config_store import ConfigStore
    from shared.secret_store import MemorySecretStore

    app = QApplication.instance() or QApplication([])
    log, xml_store = AuditLog(tmp_path / "audit.jsonl"), AuditXmlStore(tmp_path / "audit-xml.jsonl")
    factory = lambda url, user, pwd: AuditingWmlsPort(HttpxWmlsClient(url, user, pwd), log, server=url,  # noqa: E731
                                                       xml_store=xml_store)
    ctrl = Wits0Controller(ConfigStore(tmp_path / "c.json"), WitsmlController(factory), port_factory=factory,
                           secrets=MemorySecretStore())
    server = ServerConfig("DataStore de pruebas", URL, USER)
    ctrl.put_server(server)
    ctrl.set_password(server, PWD, remember=False)
    MappingPanel(ctrl).create_from_service("Depth_RN", "0110")
    ctrl.save_profile_by_name("Depth_RN")

    def call(fn, *args):
        got = []
        fn(*args, got.append)
        deadline = time.time() + 40
        while not got and time.time() < deadline:
            app.processEvents()
            ctrl.wait(50)
        assert got, "sin respuesta"
        return got[0]

    w, b, lg = f"SWC-TEST-W-FX{TS}", f"SWC-TEST-B-FX{TS}", f"SWC-TEST-L-FX{TS}"
    try:
        assert call(ctrl.create_well, server.name, w, "SWC corrección") is True
        assert call(ctrl.create_wellbore, server.name, w, b, "SWC corrección wb", "SWC corrección") is True
        assert call(ctrl.create_log, server.name, w, b, lg, "Tiempo real", "Depth_RN") is True  # log al momento
        assert (lg, "Tiempo real") in call(ctrl.browse, server.name, "log", (w, b))

        # Estado en línea: GetVersion contra el servidor del catálogo que usa un destino.
        ctrl.save_source(SourceConfig("Equipo", TransportKind.UDP, profile_name="Depth_RN", destinations=[
            Destination("D", use_panel_connection=False, url=URL, user=USER, server=server.name, well=w,
                        wellbore=b, log=lg)]))
        reports = []
        ctrl.health.connect(reports.append)
        ctrl.check_servers(force=True)
        deadline = time.time() + 30
        while not reports and time.time() < deadline:
            app.processEvents()
            ctrl.wait(50)
        assert reports and reports[-1][server.name].state == "online"
        assert reports[-1][server.name].latency_ms is not None

        # Un lote con la unidad equivocada y fuera de orden: el servidor responde -452 y queda auditado con su
        # XML; el diagnóstico encuentra los dos problemas y «Corregir todo» los resuelve en un solo reenvío.
        profile = ctrl.profile("Depth_RN")
        mnemonics = [profile.index_mnemonic, "ROPA"]
        rows = [["10", "1"], ["12", "1"], ["11", "1"]]
        bad = o.log_append_xml(w, b, lg, mnemonics, [profile.index_unit, "m/h"], rows)
        port = factory(URL, USER, PWD)
        assert port.update_in_store(ObjectType.LOG, bad).result.code == -452
        entry = log.recent()[0]
        saved = xml_store.get(entry.id)
        ctx = ErrorContext(entry.operation, entry.object_type, entry.code, entry.message, saved["xml_in"])
        d = diagnose(ctx)
        assert [f.id for f in d.fixes][:1] == ["all"], d.findings
        fixed = apply_fix("all", ctx)
        result = call(FixService(ctrl).resend, entry.server, fixed.operation, "log", fixed.batches,
                      fixed.options_in)
        assert result[0] == 1, result
        data, _ = StoreClient(HttpxWmlsClient(URL, USER, PWD)).read_log(w, b, lg)
        assert [float(r[0]) for r in data.rows] == [10.0, 11.0, 12.0]
        assert log.recent()[0].code == 1  # el reenvío corregido también quedó auditado
    finally:
        with HttpxWmlsClient(URL, USER, PWD) as clean:
            store = StoreClient(clean)
            for t, q in ((ObjectType.LOG, o.query_xml(ObjectType.LOG, w, b, lg)),
                         (ObjectType.WELLBORE, o.query_xml(ObjectType.WELLBORE, w, uid=b)),
                         (ObjectType.WELL, o.query_xml(ObjectType.WELL, uid=w))):
                try:
                    store.delete(t, q)
                except Exception:  # noqa: BLE001 - limpieza de lo que exista
                    pass
