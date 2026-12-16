import pytest

pytest.importorskip("PySide6")
from features.error_fixes.application.fix_service import FixService, code_of  # noqa: E402
from features.error_fixes.domain.diagnose import ErrorContext  # noqa: E402
from features.transmission_queue.adapters.sqlite_spool import SegmentHeader, SpoolStore  # noqa: E402
from features.wits0_ingestion.presentation.controller import Wits0Controller  # noqa: E402
from features.witsml_transmission.domain import objects as o  # noqa: E402
from features.witsml_transmission.domain.models import ObjectType, WmlsResult  # noqa: E402
from tests.ui.test_target_picker import settle  # noqa: E402
from tests.ui.test_transmission_ctrl import RT, world  # noqa: E402,F401
from tests.ui.test_wits0_panels import app  # noqa: E402,F401


def call(w, fn, *args):
    got = []
    fn(*args, got.append)
    settle(w, lambda: got)
    return got[0]


def test_code_of_reads_the_message():
    assert code_of("WMLS_UpdateInStore(log) falló con código -1056: fuera de orden") == -1056
    assert code_of("sin código") == 0


def test_resend_goes_to_the_catalog_server_with_its_account(world):
    w = world
    fx = FixService(w["ctrl"])
    assert fx.server_for_url(RT.url) == "rt" and fx.server_for_url("https://otro") is None
    result = call(w, fx.resend, RT.url, "AddToStore", "well", [o.well_xml("SWC-W7", "siete")], "")
    assert result[0] == 1 and "SWC-W7" in w["port"].objects[ObjectType.WELL]


def test_resend_without_account_explains(world):
    w = world
    result = call(w, FixService(w["ctrl"]).resend, "https://otro/witsml", "AddToStore", "well", ["<x/>"], "")
    assert isinstance(result, str) and "Configuración" in result


def test_create_parents_creates_only_what_is_missing(world):
    w = world
    xml = o.log_append_xml("W", "B9", "L", ["DMEA"], ["m"], [["1"]])
    created = call(w, FixService(w["ctrl"]).create_parents, RT.url, ErrorContext("AddToStore", "log", -481, "", xml))
    assert created == ["wellbore B9"] and w["port"].objects[ObjectType.WELLBORE]["B9"][0] == "W"


def test_quarantine_round_trip(tmp_path):
    store = SpoolStore(tmp_path / "cola.db")
    h = SegmentHeader("W", "B", "L", ("DMEA", "ROPA"), ("m", "m/h"))
    a = store.append("k", h, [["5", "1"], ["4", "1"]])
    store.quarantine([a], "-1056")
    seg = store.quarantined("k")[0]
    assert seg.last_error == "-1056" and seg.rows == [["5", "1"], ["4", "1"]]
    store.requeue(a, [["4", "1"], ["5", "1"]])
    assert store.quarantined("k") == [] and store.pending("k", 10)[0].rows[0] == ["4", "1"]
