import re
from datetime import datetime, timezone

import httpx

from features.channel_mapping.application.feeder import FeederTarget, LogFeeder
from features.channel_mapping.domain.mapping import ChannelMapping, MappingProfile
from features.transmission_queue.adapters.sqlite_spool import SpoolStore
from features.transmission_queue.application.spool_buffer import SpoolBuffer
from features.wits0_ingestion.application.fanout import DATA_ERROR, READY, DestinationSender
from features.wits0_ingestion.domain.destinations import Destination
from features.witsml_transmission.domain.capabilities import DataObjectCap
from features.witsml_transmission.domain.models import ObjectType, WmlsResponse, WmlsResult
from tests.unit.fakes import FakeWmls

NOW = datetime(2026, 12, 15, tzinfo=timezone.utc)
PROFILE = MappingProfile("p", "depth", "0110", "DMEA", "m", [ChannelMapping("0113", "ROPA", "m/h")])
PROFILE2 = MappingProfile("p", "depth", "0110", "DMEA", "m",
                          [ChannelMapping("0113", "ROPA", "m/h"), ChannelMapping("0121", "HKLA", "klbf")])


class Recording(FakeWmls):
    """Además de lo del fake, recuerda cada XML de UpdateInStore y puede simular la red caída."""

    def __init__(self):
        super().__init__()
        self.updates, self.down, self.curves = [], False, {}
        self.objects[ObjectType.WELL]["W"] = ("", "")
        self.objects[ObjectType.WELLBORE]["B"] = ("W", "")

    def update_in_store(self, object_type, xml, options_in=""):
        if self.down:
            raise httpx.ConnectError("sin red")
        self.updates.append(xml)
        return super().update_in_store(object_type, xml, options_in)

    def add_to_store(self, object_type, xml, options_in=""):
        if object_type == ObjectType.LOG:
            self.curves["L"] = re.findall(r"<mnemonic>([^<]+)</mnemonic>", xml)
        return super().add_to_store(object_type, xml, options_in)

    def get_from_store(self, object_type, query_xml, options_in=""):
        if object_type == ObjectType.LOG and "header-only" in options_in:
            infos = "".join(f'<logCurveInfo uid="{m}"><mnemonic>{m}</mnemonic></logCurveInfo>'
                            for m in self.curves.get("L", []))
            return WmlsResponse(WmlsResult(1), '<logs xmlns="http://www.witsml.org/schemas/1series" '
                                f'version="1.4.1.1"><log uidWell="W" uidWellbore="B" uid="L">{infos}</log></logs>')
        return super().get_from_store(object_type, query_xml, options_in)

    def sent_indexes(self):
        return [float(m) for x in self.updates for m in re.findall(r"<data>([^,<]+),", x)]


def make(tmp_path, port, profile=PROFILE, store=None):
    store = store or SpoolStore(tmp_path / "cola.db")
    buffer = SpoolBuffer(store, "src|A|srv|L", time_index=False)
    feeder = LogFeeder(port, profile, FeederTarget("W", "B", "L"), DataObjectCap(10, 1000), buffer=buffer)
    return store, buffer, DestinationSender(Destination("A", well="W", wellbore="B", log="L"), feeder)


def frame(d, extra=None):
    return {"0110": str(d), "0113": "1", **(extra or {})}


def test_rows_survive_a_restart_while_the_network_is_down(tmp_path):
    port = Recording()
    port.down = True
    _, _, s = make(tmp_path, port)
    for d in range(100, 130):
        s.on_frame(frame(d), NOW)
    s.send_once()                       # prepara el log y falla al enviar
    s.persist()
    port2 = Recording()
    port2.objects[ObjectType.LOG]["L"] = ("W", "B")
    port2.curves["L"] = ["DMEA", "ROPA"]
    _, buffer, s2 = make(tmp_path, port2, store=SpoolStore(tmp_path / "cola.db"))
    assert buffer.pending == 30
    assert s2.send_once() == 30 and buffer.pending == 0
    assert port2.sent_indexes() == [float(d) for d in range(100, 130)]
    assert all(len(re.findall("<data>", x)) <= 10 for x in port2.updates)  # respeta maxDataNodes


def test_data_rejection_keeps_rows_until_set_aside(tmp_path):
    port = Recording()
    store, buffer, s = make(tmp_path, port)
    s.send_once()                        # crea el log
    for d in range(100, 105):
        s.on_frame(frame(d), NOW)
    port.fail_next["update"] = WmlsResult(-1056, "fuera de orden")
    s.send_once()
    assert s.state == DATA_ERROR and buffer.pending == 5
    assert s.set_aside() == 5 and s.state == READY
    assert store.summary("src|A|srv|L").quarantined_rows == 5
    s.on_frame(frame(200), NOW)
    assert s.send_once() == 1 and port.sent_indexes()[-1] == 200.0


def test_discard_next_drops_the_failed_batch(tmp_path):
    port = Recording()
    _, buffer, s = make(tmp_path, port)
    s.send_once()
    for d in range(100, 103):
        s.on_frame(frame(d), NOW)
    port.fail_next["update"] = WmlsResult(-452, "unitList")
    s.send_once()
    assert s.discard_next() == 3 and buffer.pending == 0 and s.state == READY


def test_resume_after_drops_what_the_server_already_has(tmp_path):
    store = SpoolStore(tmp_path / "cola.db")
    buffer = SpoolBuffer(store, "k", time_index=False)
    buffer.header_fn = lambda: __import__(
        "features.transmission_queue.adapters.sqlite_spool", fromlist=["SegmentHeader"]).SegmentHeader(
        "W", "B", "L", ("DMEA", "ROPA"), ("m", "m/h"))
    for d in range(100, 106):
        buffer.add([str(d), "1"])
    buffer.commit()
    for d in range(106, 111):
        buffer.add([str(d), "1"])
    assert buffer.resume_after("105") == 6
    assert buffer.pending == 5 and store.pending("k", 100)[0].first_index == "106"


def test_profile_change_keeps_old_rows_with_their_curves(tmp_path):
    port = Recording()
    store, buffer, s = make(tmp_path, port)
    s.send_once()
    port.down = True
    s.on_frame(frame(100), NOW)
    s.send_once()
    s.persist()
    # El operador agrega una curva al perfil: el feeder nuevo escribe con dos curvas.
    port.down = False
    port.curves["L"].append("HKLA")  # el operador agregó la curva al log
    _, buffer2, s2 = make(tmp_path, port, profile=PROFILE2, store=store)
    s2.on_frame(frame(101, {"0121": "250"}), NOW)
    s2.send_once()
    first, second = port.updates[-2:]
    assert "<mnemonicList>DMEA,ROPA</mnemonicList>" in first
    assert "<mnemonicList>DMEA,ROPA,HKLA</mnemonicList>" in second


def test_refused_rows_are_counted_not_stored(tmp_path):
    port = Recording()
    _, buffer, s = make(tmp_path, port)
    buffer.accepting = False
    for d in range(100, 104):
        s.on_frame(frame(d), NOW)
    s.persist()
    assert buffer.refused == 4 and buffer.pending == 0
    assert s.snapshot()["refused"] == 4


def test_snapshot_reports_queue(tmp_path):
    port = Recording()
    port.down = True
    _, _, s = make(tmp_path, port)
    for d in range(100, 110):
        s.on_frame(frame(d), NOW)
    s.persist()
    snap = s.snapshot()
    assert snap["queued_rows"] == 10 and snap["queued_bytes"] > 0 and snap["oldest"] and snap["quarantined"] == 0


TIME_PROFILE = MappingProfile("t", "time", "", "TIME", "", [ChannelMapping("0113", "ROPA", "m/h")])


def test_queue_left_by_a_time_profile_does_not_break_a_depth_profile(tmp_path):
    """Reporte 18-dic: la misma transmisión pasó de un perfil por tiempo a uno por profundidad con filas en cola."""
    from features.transmission_queue.adapters.sqlite_spool import SegmentHeader
    store = SpoolStore(tmp_path / "cola.db")
    store.append("src|A|srv|L", SegmentHeader("W", "B", "L", ("TIME", "ROPA"), ("", "m/h")),
                 [["2026-12-18T04:18:56.000Z", "1"]])
    buffer = SpoolBuffer(store, "src|A|srv|L", time_index=False)  # antes: ValueError al crear
    buffer.header_fn = lambda: SegmentHeader("W", "B", "L", ("DMEA", "ROPA"), ("m", "m/h"))
    assert buffer.add(["100", "1"]) and buffer.add(["101", "1"])
    assert not buffer.add(["100.5", "1"])  # el orden se sigue cuidando entre filas de profundidad
    assert buffer.pending == 3             # lo viejo se conserva y se envía con su cabecera
    assert buffer.take(100, 10000, 2) == [["2026-12-18T04:18:56.000Z", "1"]]  # primero lo viejo, solo


def test_resume_after_skips_rows_of_the_other_index_kind(tmp_path):
    from features.transmission_queue.adapters.sqlite_spool import SegmentHeader
    store = SpoolStore(tmp_path / "cola.db")
    store.append("k", SegmentHeader("W", "B", "L", ("TIME", "ROPA"), ("", "m/h")), [["2026-12-18T04:18:56.000Z", "1"]])
    store.append("k", SegmentHeader("W", "B", "L", ("DMEA", "ROPA"), ("m", "m/h")), [["99", "1"], ["120", "1"]])
    buffer = SpoolBuffer(store, "k", time_index=False)
    assert buffer.resume_after("100") == 1
    assert buffer.pending == 2


def test_row_batcher_tolerates_a_last_index_of_the_other_kind():
    from features.channel_mapping.domain.mapping import RowBatcher
    b = RowBatcher(False, "2026-12-18T04:18:56.000Z")
    assert b.add(["100", "1"])
    b2 = RowBatcher(True, "2450.5")
    assert b2.add(["2026-12-18T04:18:56.000Z", "1"])


def test_prepare_explains_a_log_indexed_by_the_other_kind(tmp_path):
    port = Recording()
    port.curves["L"] = ["DMEA", "ROPA"]
    original = port.get_from_store

    def time_log(object_type, query_xml, options_in=""):
        r = original(object_type, query_xml, options_in)
        if "header-only" in options_in:
            xml = r.xml_out.replace("<logCurveInfo", "<startDateTimeIndex>2026-12-18T04:00:00Z</startDateTimeIndex>"
                                    "<endDateTimeIndex>2026-12-18T04:18:56Z</endDateTimeIndex><logCurveInfo", 1)
            return WmlsResponse(WmlsResult(1), xml)
        return r

    port.get_from_store = time_log
    port.objects[ObjectType.LOG]["L"] = ("W", "B")
    feeder = LogFeeder(port, PROFILE, FeederTarget("W", "B", "L"), DataObjectCap(10, 1000))
    import pytest
    with pytest.raises(ValueError, match="tiempo"):
        feeder.prepare()


def test_epoch_out_of_range_is_a_frame_without_index():
    from features.channel_mapping.domain.mapping import TimeSource, build_row
    p = MappingProfile("t", "time", "0105", "TIME", "", [ChannelMapping("0113", "ROPA", "m/h")],
                       time_source=TimeSource.EPOCH_CODE)
    assert build_row(p, {"0105": "1e20", "0113": "1"}, NOW) is None
    assert build_row(p, {"0105": "-5", "0113": "1"}, NOW) is None
