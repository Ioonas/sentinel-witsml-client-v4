from datetime import datetime, timedelta, timezone

from features.channel_mapping.application.feeder import FeederTarget, LogFeeder
from features.wits0_ingestion.application.fanout import DestinationSender
from features.wits0_ingestion.application.pipeline import BACKFILL_PER_PULSE, Pipeline
from features.wits0_ingestion.domain.destinations import Destination
from features.wits0_ingestion.domain.frames import FrameAssembler
from features.witsml_transmission.domain.capabilities import DataObjectCap
from features.witsml_transmission.domain.models import ObjectType
from tests.unit.fakes import FakeWmls
from tests.unit.test_pipeline import PROFILE, FakeTransport

T0 = datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc)


def sender():
    port = FakeWmls()
    port.objects[ObjectType.WELL]["W"] = ("", "")
    port.objects[ObjectType.WELLBORE]["B"] = ("W", "")
    f = LogFeeder(port, PROFILE, FeederTarget("W", "B", "L"), DataObjectCap(10000, 100000))
    f.prepare()
    sent, original = [], port.update_in_store
    port.update_in_store = lambda t, x, o="": (sent.append(x), original(t, x, o))[1]
    port.sent = sent
    return DestinationSender(Destination("Principal", log="L"), f, prepared=True), port


def sent_indexes(port):
    import re
    return [d.split(",")[0] for x in port.sent for d in re.findall(r"<data>([^<]*)</data>", x)]


def received_log():
    got = []
    return got, lambda frame, received, raw: got.append((frame, received, raw))


def test_received_frames_go_to_recorder_hook_even_when_only_monitoring():
    got, hook = received_log()
    t = FakeTransport()
    p = Pipeline(t, on_received=hook)
    p.start()
    t.on_bytes(b"&&\r\n0110 100\r\n0113 5\r\n!!")
    assert len(got) == 1
    frame, received, raw = got[0]
    assert frame == {"0110": "100", "0113": "5"} and received.tzinfo is not None
    assert "0110 100" in raw


def test_test_frames_are_not_recorded():
    got, hook = received_log()
    p = Pipeline(FakeTransport(), on_received=hook)
    p.inject(b"&&\r\n0110 100\r\n!!")
    assert got == []


def test_assembler_returns_raw_body():
    pairs = FrameAssembler().feed_with_raw(b"basura&&\r\n0110 1\r\n!!")
    assert pairs[0][0] == {"0110": "1"} and pairs[0][1].strip() == "0110 1"


def test_add_senders_starts_queuing_live_frames():
    t = FakeTransport()
    p = Pipeline(t)
    p.start()
    t.on_bytes(b"&&\r\n0110 100\r\n0113 5\r\n!!")
    assert p.queued == 0
    s, port = sender()
    cut = p.add_senders([s])
    assert cut.tzinfo is not None and p.sending
    t.on_bytes(b"&&\r\n0110 101\r\n0113 6\r\n!!")
    assert p.queued == 1


def test_backfill_dispatched_before_live():
    t = FakeTransport()
    s, port = sender()
    p = Pipeline(t, [s])
    p.start()
    t.on_bytes(b"&&\r\n0110 103\r\n0113 9\r\n!!")  # en vivo, llega mientras se prepara lo grabado
    p.backfill(iter([(T0, {"0110": "100", "0113": "1"}), (T0 + timedelta(seconds=1), {"0110": "101", "0113": "2"})]),
               total=2)
    assert p.backfill_left == 2
    p.dispatch()   # primero lo grabado
    assert p.backfill_left == 0 and p.queued == 1
    p.dispatch()   # luego lo vivo
    s.send_once()
    assert sent_indexes(port) == ["100", "101", "103"]


def test_backfill_limited_per_pulse():
    s, _ = sender()
    p = Pipeline(FakeTransport(), [s])
    n = BACKFILL_PER_PULSE + 5
    p.backfill(((T0 + timedelta(seconds=i), {"0110": str(i)}) for i in range(n)), total=n)
    assert p.dispatch() == BACKFILL_PER_PULSE
    assert p.backfill_left == 5 and not p.backfill_done
    assert p.dispatch() == 5
    assert p.backfill_done


def test_cancel_backfill_returns_frames_left():
    s, _ = sender()
    p = Pipeline(FakeTransport(), [s])
    p.backfill(iter([(T0, {"0110": "1"})] * 3), total=3)
    assert p.cancel_backfill() == 3
    assert p.backfill_done and p.dispatch() == 0
