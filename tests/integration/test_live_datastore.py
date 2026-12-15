"""
Verificación de extremo a extremo contra un DataStore WMLS 1.4.1.1 real.

Se omite salvo que existan WMLS_URL, WMLS_USER y WMLS_PASS. Las escrituras
requieren además WMLS_ALLOW_WRITES=1 y solo crean objetos con prefijo
SWC-TEST, que se borran de abajo hacia arriba al terminar.
Usar únicamente contra la instancia de pruebas.
"""
import os
import time
from datetime import datetime, timedelta, timezone

import pytest

from features.witsml_transmission.adapters.httpx_wmls_client import HttpxWmlsClient
from features.witsml_transmission.application.errors import WmlsError
from features.witsml_transmission.application.store_client import StoreClient
from features.witsml_transmission.application.well_service import WellService
from features.witsml_transmission.domain import objects as o
from features.witsml_transmission.domain import readers
from features.witsml_transmission.domain.models import ObjectType

URL, USER, PWD = (os.environ.get(k, "") for k in ("WMLS_URL", "WMLS_USER", "WMLS_PASS"))
pytestmark = pytest.mark.skipif(not (URL and USER and PWD), reason="sin credenciales WMLS")
writes = pytest.mark.skipif(os.environ.get("WMLS_ALLOW_WRITES") != "1",
                            reason="escrituras no autorizadas (WMLS_ALLOW_WRITES=1)")

TS = time.strftime("%Y%m%d%H%M%S")
W, B = f"SWC-TEST-W-{TS}", f"SWC-TEST-B-{TS}"
L_MD, L_TIME, T, M = (f"SWC-TEST-{k}-{TS}" for k in ("LMD", "LTIME", "T", "M"))


@pytest.fixture(scope="module")
def port():
    with HttpxWmlsClient(URL, USER, PWD) as p:
        yield p


@pytest.fixture(scope="module")
def client(port):
    c = StoreClient(port)
    c.load_capabilities()
    return c


# ---- descubrimiento ---------------------------------------------------------

def test_get_version(client):
    assert "1.4.1.1" in client.version()


def test_get_cap_profile(client):
    caps = client.capabilities
    assert caps.schema_version == "1.4.1.1" and caps.api_version == "1.4.1"
    for o_type in ("well", "wellbore", "log", "mudLog", "trajectory"):
        for fn in ("WMLS_GetFromStore", "WMLS_AddToStore", "WMLS_UpdateInStore", "WMLS_DeleteFromStore"):
            assert caps.supports(fn, o_type), (fn, o_type)
    assert caps.supports("WMLS_GetFromStore", "changeLog")


def test_get_base_msg(client):
    assert client.base_message(-432)


def test_response_is_gzip(client, port):
    client.version()
    assert port.last_content_encoding == "gzip"


# ---- lectura sobre el dataset existente ----------------------------------------

DS = {k: f"SWC-TEST-DS-{k}-{TS}" for k in ("W", "B", "L", "T", "M")}


@pytest.fixture(scope="module")
def dataset(client):
    """
    Objetos para las pruebas de lectura. Si el servidor está vacío (por ejemplo,
    tras reiniciar la base) y las escrituras están autorizadas, crea un conjunto
    SWC-TEST propio y lo borra al terminar. Sin escrituras, usa lo que exista.
    """
    created = []
    if os.environ.get("WMLS_ALLOW_WRITES") == "1":
        w, b = DS["W"], DS["B"]
        client.add(ObjectType.WELL, o.well_xml(w, "SWC dataset de lectura"))
        client.add(ObjectType.WELLBORE, o.wellbore_xml(w, b, "SWC wellbore de lectura", name_well="SWC dataset de lectura"))
        client.add(ObjectType.LOG, o.log_xml(w, b, DS["L"], "SWC log de lectura", ("MD", "m"),
                                             [("MD", "m"), ("ROP", "m/h")],
                                             [[str(100 + i), str(i)] for i in range(25)]))
        client.add(ObjectType.TRAJECTORY, o.trajectory_xml(w, b, DS["T"], "SWC tray de lectura", [
            o.TrajectoryStation(f"S{i}", 100.0 * i, incl=float(i), azi=10.0 * i) for i in range(1, 6)]))
        client.add(ObjectType.MUDLOG, o.mudlog_xml(w, b, DS["M"], "SWC mud de lectura", [
            o.GeologyInterval("G1", 100, 110), o.GeologyInterval("G2", 110, 120)]))
        created = [(ObjectType.LOG, DS["L"]), (ObjectType.TRAJECTORY, DS["T"]), (ObjectType.MUDLOG, DS["M"])]
    yield
    for object_type, uid in created:
        client.delete(object_type, o.query_xml(object_type, DS["W"], DS["B"], uid))
    if created:
        client.delete(ObjectType.WELLBORE, o.query_xml(ObjectType.WELLBORE, DS["W"], uid=DS["B"]))
        client.delete(ObjectType.WELL, o.query_xml(ObjectType.WELL, uid=DS["W"]))


def _first_with_data(client, object_type):
    ids = client.list_ids(object_type)
    ours = [i for i in ids if i.uid in DS.values()]
    if not ids:
        pytest.skip(f"no hay {object_type.value} en el servidor")
    return (ours or ids)[0]


def test_sq001_to_sq009_ids_and_details(client, dataset):
    well = _first_with_data(client, ObjectType.WELL)
    assert client.get_details(ObjectType.WELL, uid=well.uid).xml_out
    wbs = client.list_ids(ObjectType.WELLBORE, well.uid)
    for wb in wbs[:1]:
        assert client.get_details(ObjectType.WELLBORE, wb.uid_well, uid=wb.uid).xml_out


def test_sq010_header_and_sq015_log_read_in_chunks(client, dataset):
    log = _first_with_data(client, ObjectType.LOG)
    header = client.get_header(ObjectType.LOG, log.uid_well, log.uid_wellbore, log.uid)
    assert "logData" not in header.xml_out
    full, info = client.read_log(log.uid_well, log.uid_wellbore, log.uid)
    small, small_info = client.read_log(log.uid_well, log.uid_wellbore, log.uid, max_return_nodes=7)
    assert len(small.rows) == len(full.rows), "la lectura por tramos pierde o duplica filas"
    if len(full.rows) > 7:
        assert small_info.partial_responses > 0, "el servidor no respondió +2 con maxReturnNodes"


def test_request_latest_values(client, dataset):
    log = _first_with_data(client, ObjectType.LOG)
    latest = client.latest_values(log.uid_well, log.uid_wellbore, log.uid, 1)
    assert latest.mnemonics


def test_sq012_sq013_trajectory(client, dataset):
    t = _first_with_data(client, ObjectType.TRAJECTORY)
    all_st, _ = client.read_trajectory(t.uid_well, t.uid_wellbore, t.uid)
    loc, info = client.read_trajectory(t.uid_well, t.uid_wellbore, t.uid, location_only=True,
                                       max_return_nodes=2)
    assert [s.uid for s in loc] == [s.uid for s in all_st]


def test_mudlog_read(client, dataset):
    m = _first_with_data(client, ObjectType.MUDLOG)
    assert client.get_header(ObjectType.MUDLOG, m.uid_well, m.uid_wellbore, m.uid).xml_out
    client.read_mudlog(m.uid_well, m.uid_wellbore, m.uid)


def test_sq016_changelog(client):
    since = (datetime.now(timezone.utc) - timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    client.changes_since(since)


def test_object_selection_capability(client):
    assert client.object_selection_capability(ObjectType.WELL)


# ---- ciclo completo de escritura ----------------------------------------------

@writes
def test_full_write_cycle(client, port):
    svc = WellService(port)
    created = []
    try:
        # well y wellbore: crear y luego actualizar
        assert svc.save_well(W, "SWC prueba", time_zone="-06:00") == "created"
        created.append((ObjectType.WELL, o.query_xml(ObjectType.WELL, uid=W)))
        assert svc.save_well(W, "SWC prueba 2", time_zone="-06:00") == "updated"
        assert svc.save_wellbore(W, B, "SWC wellbore", name_well="SWC prueba 2") == "created"
        created.append((ObjectType.WELLBORE, o.query_xml(ObjectType.WELLBORE, W, uid=B)))

        # log de profundidad: crear, agregar filas, borrar filas y curva
        rows = [[str(100 + i), str(10 + i), str(i)] for i in range(20)]
        client.add(ObjectType.LOG, o.log_xml(W, B, L_MD, "SWC log MD", ("MD", "m"),
                                             [("MD", "m"), ("ROP", "m/h"), ("WOB", "klbf")], rows))
        created.append((ObjectType.LOG, o.query_xml(ObjectType.LOG, W, B, L_MD)))
        client.update(ObjectType.LOG, o.log_append_xml(
            W, B, L_MD, ["MD", "ROP"], ["m", "m/h"], [[str(120 + i), str(30 + i)] for i in range(5)]))
        data, info = client.read_log(W, B, L_MD, max_return_nodes=6)
        assert len(data.rows) == 25 and info.partial_responses >= 1
        # WOB se omitió en el append: debe quedar nulo, no con un valor arrastrado.
        assert data.mnemonics == ["MD", "ROP", "WOB"] and data.rows[-1][2] == ""
        client.delete(ObjectType.LOG, o.log_rows_delete_xml(W, B, L_MD, start=120, end=124, uom="m"))
        assert len(client.read_log(W, B, L_MD)[0].rows) == 20
        client.delete(ObjectType.LOG, o.log_curve_delete_xml(W, B, L_MD, "WOB"))
        assert "WOB" not in client.read_log(W, B, L_MD)[0].mnemonics
        latest = client.latest_values(W, B, L_MD, 1)
        assert latest.rows and latest.rows[-1][0] == "119"

        # log de tiempo
        t0 = datetime(2026, 12, 1, tzinfo=timezone.utc)
        trows = [[(t0 + timedelta(seconds=i)).strftime("%Y-%m-%dT%H:%M:%S.000Z"), str(i)] for i in range(10)]
        client.add(ObjectType.LOG, o.log_xml(W, B, L_TIME, "SWC log tiempo", ("TIME", "s"),
                                             [("TIME", "s"), ("ROP", "m/h")], trows, index_type=o.TIME_INDEX))
        created.append((ObjectType.LOG, o.query_xml(ObjectType.LOG, W, B, L_TIME)))
        tdata, _ = client.read_log(W, B, L_TIME, time_index=True, max_return_nodes=3)
        assert len(tdata.rows) == 10

        # trajectory: crear, agregar estación, borrar estación
        st = [o.TrajectoryStation(f"S{i}", 100.0 * i, tvd=99.0 * i, incl=0.5 * i, azi=10.0 * i) for i in range(1, 6)]
        client.add(ObjectType.TRAJECTORY, o.trajectory_xml(W, B, T, "SWC tray", st))
        created.append((ObjectType.TRAJECTORY, o.query_xml(ObjectType.TRAJECTORY, W, B, T)))
        client.update(ObjectType.TRAJECTORY, o.trajectory_stations_update_xml(
            W, B, T, [o.TrajectoryStation("S6", 600.0, incl=3.0, azi=60.0)]))
        stations, _ = client.read_trajectory(W, B, T, max_return_nodes=2)
        assert [s.uid for s in stations] == ["S1", "S2", "S3", "S4", "S5", "S6"]
        client.delete(ObjectType.TRAJECTORY, o.trajectory_station_delete_xml(W, B, T, "S6"))
        assert [s.uid for s in client.read_trajectory(W, B, T)[0]] == ["S1", "S2", "S3", "S4", "S5"]

        # mudLog: crear y agregar intervalo
        client.add(ObjectType.MUDLOG, o.mudlog_xml(W, B, M, "SWC mud", [o.GeologyInterval("G1", 100, 110)]))
        created.append((ObjectType.MUDLOG, o.query_xml(ObjectType.MUDLOG, W, B, M)))
        client.update(ObjectType.MUDLOG, o.mudlog_intervals_update_xml(W, B, M, [o.GeologyInterval("G2", 110, 120)]))
        assert [g.uid for g in client.read_mudlog(W, B, M)[0]] == ["G1", "G2"]
        client.delete(ObjectType.MUDLOG, o.mudlog_interval_delete_xml(W, B, M, "G2"))
        assert [g.uid for g in client.read_mudlog(W, B, M)[0]] == ["G1"]

        # changeLog refleja las altas
        since = (datetime.now(timezone.utc) - timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        uids = {c.uid_object for c in client.changes_since(since)}
        assert {W, B, L_MD}.issubset(uids)
        added = {c.uid_object for c in client.changes_since(since, change_type="add")}   # SQ-017
        assert {W, T, M}.issubset(added)
        log_changes = client.changes_since(since, object_type="log")                     # SQ-018
        assert log_changes and all(c.object_type == "log" for c in log_changes)

        # borrar un padre con dependientes debe fallar (-432) sin cascada
        with pytest.raises(WmlsError) as exc:
            client.delete(ObjectType.WELLBORE, o.query_xml(ObjectType.WELLBORE, W, uid=B))
        assert exc.value.code == -432
    finally:
        for object_type, query in sorted(
                created, key=lambda c: [ObjectType.LOG, ObjectType.MUDLOG, ObjectType.TRAJECTORY,
                                        ObjectType.WELLBORE, ObjectType.WELL].index(c[0])):
            try:
                client.delete(object_type, query)
            except WmlsError:
                pass
    assert not client.list_ids(ObjectType.WELL) or W not in {w.uid for w in client.list_ids(ObjectType.WELL)}


@writes
def test_server_generated_uid(client):
    uid = client.add(ObjectType.WELL, o.well_xml("", f"SWC-TEST-UIDGEN-{TS}"))
    try:
        assert uid, "el servidor no devolvió el uid generado en SuppMsgOut"
        assert uid in {w.uid for w in client.list_ids(ObjectType.WELL)}
    finally:
        if uid:
            client.delete(ObjectType.WELL, o.query_xml(ObjectType.WELL, uid=uid))


# ---- sondas de conformidad del servidor ---------------------------------------
# Cada prueba exige el comportamiento del Store API. Las marcadas xfail(strict)
# documentan defectos abiertos del DataStore: cuando el servidor se corrija,
# fallarán como XPASS para avisar que hay que quitar la marca.

def test_server_rejects_getcap_without_data_version(port):
    """§6.3.2: sin dataVersion el servidor MUST responder -424."""
    assert port.get_cap("").result.code == -424


def test_server_rejects_unknown_option(port):
    """§6.1.7: palabra clave no reconocida -> -440 (o -442 si no está en capServer)."""
    code = port.get_from_store(ObjectType.WELL, o.query_xml(ObjectType.WELL), "fooBar=1").result.code
    assert code in (-440, -442)


def test_server_open_ended_log_range(client, port, dataset):
    """§6.6.4/§6.5.4.1: con solo el mínimo se devuelven todos los nodos >= mínimo."""
    log = _first_with_data(client, ObjectType.LOG)
    full, _ = client.read_log(log.uid_well, log.uid_wellbore, log.uid)
    if len(full.rows) < 2:
        pytest.skip("log con menos de 2 filas")
    first = full.rows[0][0]
    rng = readers.log_range(client.get_header(ObjectType.LOG, log.uid_well, log.uid_wellbore, log.uid).xml_out)
    r = port.get_from_store(ObjectType.LOG, o.log_query_xml(log.uid_well, log.uid_wellbore, log.uid,
                                                            start=first, uom=rng.uom),
                            "returnElements=data-only")
    assert len(readers.log_data(r.xml_out).rows) == len(full.rows)


@writes
def test_server_deletes_only_the_station(port):
    w, b, t = f"SWC-TEST-W-Q{TS}", f"SWC-TEST-B-Q{TS}", f"SWC-TEST-T-Q{TS}"
    try:
        port.add_to_store(ObjectType.WELL, o.well_xml(w, "sonda"))
        port.add_to_store(ObjectType.WELLBORE, o.wellbore_xml(w, b, "sonda"))
        port.add_to_store(ObjectType.TRAJECTORY, o.trajectory_xml(
            w, b, t, "sonda", [o.TrajectoryStation("S1", 100.0), o.TrajectoryStation("S2", 200.0)]))
        port.delete_from_store(ObjectType.TRAJECTORY, o.trajectory_station_delete_xml(w, b, t, "S2"))
        r = port.get_from_store(ObjectType.TRAJECTORY, o.query_xml(ObjectType.TRAJECTORY, w, b, t),
                                "returnElements=all")
        assert [s.uid for s in readers.trajectory_stations(r.xml_out)] == ["S1"]
    finally:
        port.delete_from_store(ObjectType.TRAJECTORY, o.query_xml(ObjectType.TRAJECTORY, w, b, t))
        port.delete_from_store(ObjectType.WELLBORE, o.query_xml(ObjectType.WELLBORE, w, uid=b))
        port.delete_from_store(ObjectType.WELL, o.query_xml(ObjectType.WELL, uid=w))


def test_server_supports_request_private_group_only(port):
    """§6.6.2.1: requestPrivateGroupOnly — 'A server MUST support this option'."""
    r = port.get_from_store(ObjectType.WELL, o.query_xml(ObjectType.WELL),
                            "returnElements=id-only;requestPrivateGroupOnly=false")
    assert r.result.ok


@writes
def test_server_validates_write_schema(port):
    """§6.4.2: XMLin que no cumple el write schema -> -409."""
    w, b = f"SWC-TEST-W-X{TS}", f"SWC-TEST-B-X{TS}"
    ns = 'xmlns="http://www.witsml.org/schemas/1series" version="1.4.1.1"'
    try:
        port.add_to_store(ObjectType.WELL, o.well_xml(w, "sonda"))
        bad = f'<wellbores {ns}><wellbore uidWell="{w}" uid="{b}"><name>x</name></wellbore></wellbores>'
        assert port.add_to_store(ObjectType.WELLBORE, bad).result.code == -409
    finally:
        port.delete_from_store(ObjectType.WELLBORE, o.query_xml(ObjectType.WELLBORE, w, uid=b))
        port.delete_from_store(ObjectType.WELL, o.query_xml(ObjectType.WELL, uid=w))


# ---- reglas de alta del DataStore (docs/datos-de-creacion.md) -------------------

_NS = 'xmlns="http://www.witsml.org/schemas/1series" version="1.4.1.1"'


def _lci(m, u, t="double"):
    unit = f"<unit>{u}</unit>" if u else ""
    return f'<logCurveInfo uid="{m}"><mnemonic>{m}</mnemonic>{unit}<typeLogData>{t}</typeLogData></logCurveInfo>'


_DEPTH = "<indexType>measured depth</indexType><indexCurve>MD</indexCurve>"
_ROWS = "<logData><mnemonicList>MD,ROP</mnemonicList><unitList>m,m/h</unitList>"


def _interval(top, bottom):
    return (f'<geologyInterval uid="G1"><typeLithology>interpreted</typeLithology>'
            f'<mdTop uom="m">{top}</mdTop><mdBottom uom="m">{bottom}</mdBottom></geologyInterval>')


# Decisiones del 14-dic-2026 (docs/datos-de-creacion.md). Código esperado; None = se acepta.
_CREATION_RULES = {
    "1 unidad de curva fuera del diccionario (Store API §8.2)":
        ("log", _DEPTH + _lci("MD", "m") + _lci("ROP", "metros"), None),
    "1 unidad de curva deprecada": ("log", _DEPTH + _lci("MD", "m") + _lci("ROP", "cu ft"), None),
    "2 unitList distinta a logCurveInfo":
        ("log", _DEPTH + _lci("MD", "m") + _lci("ROP", "m/h")
         + "<logData><mnemonicList>MD,ROP</mnemonicList><unitList>ft,m/h</unitList><data>1,1</data></logData>", -452),
    "3 filas fuera de orden":
        ("log", _DEPTH + _lci("MD", "m") + _lci("ROP", "m/h") + _ROWS + "<data>2,1</data><data>1,1</data></logData>",
         -1056),
    "4 curva índice de profundidad tipo string": ("log", _DEPTH + _lci("MD", "m", "string"), -1057),
    "4 curva índice tipo unknown": ("log", _DEPTH + _lci("MD", "m", "unknown"), None),
    "5 intervalo con tope mayor que la base": ("mudLog", _interval(5, 2), -1058),
    "5 intervalo puntual (tope igual a la base)": ("mudLog", _interval(2, 2), None),
    "6 log con filas y sin curvas": ("log", _DEPTH + _ROWS + "<data>1,1</data></logData>", -1059),
    "6 log sin filas y sin curvas": ("log", _DEPTH, None),
}


@writes
@pytest.mark.parametrize("case", list(_CREATION_RULES))
def test_server_creation_rules(port, case):
    kind, body, expected = _CREATION_RULES[case]
    w, b, uid = f"SWC-TEST-W-V{TS}", f"SWC-TEST-B-V{TS}", f"SWC-TEST-X-{abs(hash(case)) % 10**6}"
    port.add_to_store(ObjectType.WELL, o.well_xml(w, "reglas"))
    port.add_to_store(ObjectType.WELLBORE, o.wellbore_xml(w, b, "reglas", name_well="reglas"))
    head = (f'uidWell="{w}" uidWellbore="{b}" uid="{uid}"><nameWell>reglas</nameWell>'
            f'<nameWellbore>reglas</nameWellbore><name>x</name>')
    object_type = ObjectType.LOG if kind == "log" else ObjectType.MUDLOG
    tag = object_type.value
    try:
        result = port.add_to_store(object_type, f"<{tag}s {_NS}><{tag} {head}{body}</{tag}></{tag}s>").result
        if expected is None:
            assert result.ok, f"{case}: se esperaba aceptación y respondió {result.code} {result.supp_msg}"
        else:
            assert result.code == expected, f"{case}: se esperaba {expected} y respondió {result.code}"
    finally:
        port.delete_from_store(object_type, o.query_xml(object_type, w, b, uid))
        port.delete_from_store(ObjectType.WELLBORE, o.query_xml(ObjectType.WELLBORE, w, uid=b))
        port.delete_from_store(ObjectType.WELL, o.query_xml(ObjectType.WELL, uid=w))
