import pytest

from features.witsml_transmission.application.errors import WmlsError
from features.witsml_transmission.application.store_client import (
    NoProgressError,
    StoreClient,
    UnsafeOperationError,
    UnsupportedError,
)
from features.witsml_transmission.domain.capabilities import DataObjectCap, ServerCapabilities
from features.witsml_transmission.domain.models import ObjectType, WmlsResponse, WmlsResult
from features.witsml_transmission.domain import objects as o
from features.witsml_transmission.domain.objects import well_xml
from tests.unit.fakes import FakeWmls

NS = 'xmlns="http://www.witsml.org/schemas/1series" version="1.4.1.1"'


def _log(rows, code=1, direction=""):
    d = f"<direction>{direction}</direction>" if direction else ""
    data = "".join(f"<data>{','.join(r)}</data>" for r in rows)
    xml = (f'<logs {NS}><log uidWell="W" uidWellbore="B" uid="L">{d}<logData>'
           f"<mnemonicList>MD,GR</mnemonicList><unitList>m,gAPI</unitList>{data}</logData></log></logs>")
    return WmlsResponse(WmlsResult(code), xml)


def _traj(stations, code=1):
    st = "".join(f'<trajectoryStation uid="{u}"><md uom="m">{md}</md></trajectoryStation>' for u, md in stations)
    return WmlsResponse(WmlsResult(code), f'<trajectorys {NS}><trajectory uid="T">{st}</trajectory></trajectorys>')


def test_read_log_follows_partial_results_without_duplicating_boundary():
    port = FakeWmls()
    port.scripted = [
        _log([["1", "10"], ["2", "20"], ["3", "30"]], code=2),
        _log([["3", "30"], ["4", "40"], ["5", "50"]], code=2),
        _log([["5.0", "50"], ["6", "60"]], code=1),
    ]
    data, info = StoreClient(port).read_log("W", "B", "L", start=1, end=6, uom="m")
    assert [r[0] for r in data.rows] == ["1", "2", "3", "4", "5", "6"]
    assert (info.chunks, info.partial_responses) == (3, 2)
    assert data.mnemonics == ["MD", "GR"]


def test_read_log_closes_open_range_with_header_end():
    port = FakeWmls()
    header = WmlsResponse(WmlsResult(1), f'<logs {NS}><log uid="L"><startIndex uom="m">1</startIndex>'
                                         '<endIndex uom="m">4</endIndex></log></logs>')
    port.scripted = [_log([["1", "a"], ["2", "b"]], code=2), header, _log([["2", "b"], ["3", "c"], ["4", "d"]])]
    seen = []
    original = port.get_from_store
    port.get_from_store = lambda t, q, o="": (seen.append(q), original(t, q, o))[1]
    data, _ = StoreClient(port).read_log("W", "B", "L")
    assert [r[0] for r in data.rows] == ["1", "2", "3", "4"]
    assert '<endIndex uom="m">4</endIndex>' in seen[2] and '<startIndex uom="m">2</startIndex>' in seen[2]


def test_read_log_keeps_genuine_duplicate_indexes():
    port = FakeWmls()
    port.scripted = [
        _log([["1", "10"], ["2", "20"], ["2", "21"]], code=2),
        _log([["2", "20"], ["2", "21"], ["2", "22"], ["3", "30"]], code=1),
    ]
    data, _ = StoreClient(port).read_log("W", "B", "L", start=1, end=3)
    assert [r[1] for r in data.rows] == ["10", "20", "21", "22", "30"]


def test_read_log_decreasing_continues_with_end_index():
    port = FakeWmls()
    port.scripted = [
        _log([["9", "a"], ["8", "b"]], code=2, direction="decreasing"),
        _log([["8", "b"], ["7", "c"]], code=1, direction="decreasing"),
    ]
    data, _ = StoreClient(port).read_log("W", "B", "L", start=7, end=9)
    assert [r[0] for r in data.rows] == ["9", "8", "7"]


def test_read_log_stops_when_server_does_not_advance():
    port = FakeWmls()
    port.scripted = [_log([["1", "1"]], code=2), _log([["1", "1"]], code=2)]
    with pytest.raises(NoProgressError):
        StoreClient(port).read_log("W", "B", "L", start=1, end=9)


def test_read_trajectory_dedups_by_station_uid():
    port = FakeWmls()
    port.scripted = [_traj([("S1", 100), ("S2", 200)], code=2), _traj([("S2", 200), ("S3", 300)])]
    stations, info = StoreClient(port).read_trajectory("W", "B", "T")
    assert [s.uid for s in stations] == ["S1", "S2", "S3"] and info.partial_responses == 1


def test_latest_values_respects_server_maximum():
    client = StoreClient(FakeWmls())
    client.capabilities = ServerCapabilities(max_request_latest_values=500,
                                             functions={"WMLS_GetFromStore": {"log": DataObjectCap()}})
    with pytest.raises(ValueError):
        client.latest_values("W", "B", "L", 501)


def test_unsupported_and_read_only_are_rejected_locally():
    port = FakeWmls()
    client = StoreClient(port)
    with pytest.raises(UnsupportedError):
        client.add(ObjectType.CHANGELOG, "<changeLogs/>")
    client.capabilities = ServerCapabilities(functions={"WMLS_GetFromStore": {"well": DataObjectCap()}})
    with pytest.raises(UnsupportedError):
        client.list_ids(ObjectType.LOG)
    assert port.calls == []


def test_add_returns_server_generated_uid():
    port = FakeWmls()
    port.add_to_store = lambda t, x, o="": WmlsResponse(WmlsResult(1, "abc-123 creado"))
    assert StoreClient(port).add(ObjectType.WELL, well_xml("", "Pozo")) == "abc-123"


def test_getcap_always_sends_data_version():
    port = FakeWmls()
    port.get_cap = lambda options: (_ for _ in ()).throw(AssertionError(options)) \
        if options != "dataVersion=1.4.1.1" else WmlsResponse(
            WmlsResult(1), capabilities_out='<capServers><capServer apiVers="1.4.1"/></capServers>')
    assert StoreClient(port).load_capabilities().api_version == "1.4.1"


def test_negative_result_raises():
    port = FakeWmls()
    port.scripted = [WmlsResponse(WmlsResult(-425, "header-only"))]
    with pytest.raises(WmlsError) as exc:
        StoreClient(port).get_header(ObjectType.LOG, "W", "B", "L")
    assert exc.value.code == -425


def test_delete_never_requests_cascade():
    port = FakeWmls()
    StoreClient(port).delete(ObjectType.WELL, '<wells><well uid="W"/></wells>')
    assert port.calls == [("delete", ObjectType.WELL, "")]


def test_station_delete_blocked_on_datastore_103():
    port = FakeWmls()
    client = StoreClient(port)
    client.capabilities = ServerCapabilities(
        name="Sentinel RT&WS WITSML DataStore", version="1.0.3",
        functions={"WMLS_DeleteFromStore": {"trajectory": DataObjectCap()}})
    with pytest.raises(UnsafeOperationError):
        client.delete(ObjectType.TRAJECTORY, o.trajectory_station_delete_xml("W", "B", "T", "S1"))
    client.delete(ObjectType.TRAJECTORY, o.query_xml(ObjectType.TRAJECTORY, "W", "B", "T"))
    assert port.calls == [("delete", ObjectType.TRAJECTORY, "")]
