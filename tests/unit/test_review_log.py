"""Repaso: en un log de profundidad, lo que no avanza (o no trae profundidad) va a un log por tiempo aparte."""
import re
from datetime import datetime, timedelta, timezone

from features.channel_mapping.application.feeder import FeederTarget, LogFeeder
from features.channel_mapping.domain.mapping import ChannelMapping, MappingProfile, review_profile
from features.wits0_ingestion.application.fanout import DestinationSender
from features.wits0_ingestion.domain.destinations import Destination
from features.wits0_ingestion.domain.not_sent import not_sent, not_sent_text
from features.witsml_transmission.domain.capabilities import DataObjectCap
from features.witsml_transmission.domain.models import ObjectType
from tests.unit.fakes import FakeWmls

PROFILE = MappingProfile("Perforación", "depth", "0110", "DMEA", "m",
                         [ChannelMapping("0113", "ROPA", "m/h"), ChannelMapping("0121", "SPPA", "kPa")])
T0 = datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc)


def test_review_profile_time_index_with_depth_curve():
    r = review_profile(PROFILE, depth_offset=1.5)
    assert r.is_time and r.index_mnemonic == "TIME" and r.index_code == ""
    assert r.mnemonics() == ["TIME", "DMEA", "ROPA", "SPPA"]
    depth = r.channels[0]
    assert (depth.code, depth.unit, depth.offset) == ("0110", "m", 1.5)
    assert r.errors() == []


def test_time_profile_has_no_review():
    assert review_profile(MappingProfile("t", "time", "", "TIME", "", [ChannelMapping("0113", "ROPA", "m/h")])) is None


def test_feeder_reports_why_a_frame_was_not_queued():
    port = server()
    f = LogFeeder(port, PROFILE, FeederTarget("W", "B", "L"), DataObjectCap(100, 1000))
    assert f.on_frame({"0110": "100", "0113": "1"}, T0) is None
    assert f.on_frame({"0110": "99", "0113": "1"}, T0) == "out_of_order"
    assert f.on_frame({"0113": "1"}, T0) == "without_index"


def server():
    p = FakeWmls()
    p.objects[ObjectType.WELL]["W"] = ("", "")
    p.objects[ObjectType.WELLBORE]["B"] = ("W", "")
    sent = []
    original = p.update_in_store
    p.update_in_store = lambda t, x, o="": (sent.append(x), original(t, x, o))[1]
    p.sent = sent
    return p


def make(review=True):
    port = server()
    main = LogFeeder(port, PROFILE, FeederTarget("W", "B", "L", "RT"), DataObjectCap(100, 1000))
    rev = LogFeeder(port, review_profile(PROFILE), FeederTarget("W", "B", "L-repaso", "RT (repaso)"),
                    DataObjectCap(100, 1000)) if review else None
    s = DestinationSender(Destination("Principal", log="L"), main, review=rev)
    return s, port


def rows_of(port, uid):
    return [d for x in port.sent if f'uid="{uid}"' in x for d in re.findall(r"<data>([^<]*)</data>", x)]


def test_out_of_order_and_without_index_go_to_review():
    s, port = make()
    s.on_frame({"0110": "100", "0113": "5", "0121": "200"}, T0)
    s.on_frame({"0110": "101", "0113": "6", "0121": "210"}, T0 + timedelta(seconds=1))
    s.on_frame({"0110": "95", "0113": "7", "0121": "220"}, T0 + timedelta(seconds=2))   # repaso
    s.on_frame({"0113": "8", "0121": "230"}, T0 + timedelta(seconds=3))                  # sin profundidad
    s.send_once()
    assert "L-repaso" in port.objects[ObjectType.LOG]
    assert [r.split(",")[0] for r in rows_of(port, "L")] == ["100", "101"]
    review = rows_of(port, "L-repaso")
    assert review == ["2026-12-18T10:00:02.000Z,95,7,220", "2026-12-18T10:00:03.000Z,,8,230"]
    snap = s.snapshot()
    assert snap["review_rows"] == 2 and snap["review_log"] == "L-repaso"
    assert not_sent(snap) == 0
    assert "2 al log de repaso L-repaso" in not_sent_text(snap)


def test_review_log_is_created_only_when_needed():
    s, port = make()
    s.on_frame({"0110": "100", "0113": "5"}, T0)
    s.send_once()
    assert "L-repaso" not in port.objects[ObjectType.LOG]


def test_review_failure_does_not_stop_the_main_log():
    s, port = make()
    original = port.update_in_store

    def flaky(t, x, o=""):
        if 'uid="L-repaso"' in x:
            raise ConnectionError("caída")
        return original(t, x, o)

    s.on_frame({"0110": "100", "0113": "5"}, T0)
    s.on_frame({"0110": "90", "0113": "5"}, T0 + timedelta(seconds=1))
    port.update_in_store = flaky
    s.send_once()
    assert s.state == "ready" and s.message == ""
    snap = s.snapshot()
    assert snap["review_pending"] == 1 and "caída" in snap["review_error"]
    port.update_in_store = original
    s.on_frame({"0110": "101", "0113": "5"}, T0 + timedelta(seconds=2))
    s.send_once()
    assert s.snapshot()["review_rows"] == 1


def test_review_disabled_counts_as_before():
    s, port = make(review=False)
    s.on_frame({"0110": "100", "0113": "5"}, T0)
    s.on_frame({"0110": "95", "0113": "5"}, T0)
    s.send_once()
    snap = s.snapshot()
    assert not_sent(snap) == 1 and "repaso" in not_sent_text(snap) and "review_log" not in snap
