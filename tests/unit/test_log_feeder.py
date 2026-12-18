from datetime import datetime, timezone

import pytest

from features.channel_mapping.application.feeder import FeederTarget, LogFeeder
from features.channel_mapping.domain.mapping import ChannelMapping, MappingProfile
from features.witsml_transmission.domain.capabilities import DataObjectCap
from features.witsml_transmission.domain.models import ObjectType, WmlsResponse, WmlsResult
from tests.unit.fakes import FakeWmls

NOW = datetime(2026, 12, 14, tzinfo=timezone.utc)
PROFILE = MappingProfile("p", "depth", "0110", "DMEA", "m", [ChannelMapping("0113", "ROPA", "m/h")])
TARGET = FeederTarget("W", "B", "L", log_name="Tiempo real", name_well="Pozo", name_wellbore="WB")


@pytest.fixture
def port():
    p = FakeWmls()
    p.objects[ObjectType.WELL]["W"] = ("", "")
    p.objects[ObjectType.WELLBORE]["B"] = ("W", "")
    return p


def test_prepare_creates_missing_log_with_profile_curves(port):
    created = []
    original = port.add_to_store
    port.add_to_store = lambda t, x, o="": (created.append(x), original(t, x, o))[1]
    feeder = LogFeeder(port, PROFILE, TARGET, DataObjectCap(100, 1000))
    assert feeder.prepare() == "created"
    assert "L" in port.objects[ObjectType.LOG]
    assert "<indexCurve>DMEA</indexCurve>" in created[0] and "<mnemonic>ROPA</mnemonic>" in created[0]
    # El nulo WITS se declara en el log y en cada curva (Store API 1.4.1.1, logData).
    assert "<indexCurve>DMEA</indexCurve><nullValue>-999.25</nullValue>" in created[0]
    assert "<unit>m/h</unit><nullValue>-999.25</nullValue>" in created[0]


def test_prepare_refuses_invalid_profile(port):
    bad = MappingProfile("p", "depth", "0110", "DMEA", "s", [ChannelMapping("0113", "ROPA", "m/h")])
    with pytest.raises(ValueError):
        LogFeeder(port, bad, TARGET, DataObjectCap(100, 1000)).prepare()


def test_frames_are_sent_in_batches_with_limits(port):
    feeder = LogFeeder(port, PROFILE, TARGET, DataObjectCap(max_data_nodes=2, max_data_points=100))
    feeder.prepare()
    for d in ["100", "101", "101", "102"]:
        feeder.on_frame({"0110": d, "0113": "5"}, NOW)
    feeder.on_frame({"0113": "5"}, NOW)  # sin índice
    assert feeder.flush() == 2 and feeder.flush() == 1 and feeder.flush() == 0
    s = feeder.stats
    assert (s.sent_rows, s.out_of_order, s.without_index, s.batches) == (3, 1, 1, 2)
    assert [c[0] for c in port.calls].count("update") == 2


def test_failed_send_keeps_rows_for_retry(port):
    feeder = LogFeeder(port, PROFILE, TARGET, DataObjectCap(100, 1000))
    feeder.prepare()
    feeder.on_frame({"0110": "100", "0113": "1"}, NOW)
    port.fail_next["update"] = WmlsResult(-1056, "fuera de orden")
    assert feeder.flush() == 0
    assert "WMLS_UpdateInStore(log)" in feeder.stats.last_error and "-1056" in feeder.stats.last_error
    assert feeder.pending == 1
    assert feeder.flush() == 1 and feeder.stats.last_error == ""


def test_prepare_continues_after_existing_end_index(port):
    port.objects[ObjectType.LOG]["L"] = ("W", "B")
    header = WmlsResponse(WmlsResult(1), '<logs xmlns="http://www.witsml.org/schemas/1series" version="1.4.1.1">'
                          '<log uid="L"><startIndex uom="m">1</startIndex><endIndex uom="m">150</endIndex>'
                          '<logCurveInfo uid="DMEA"><mnemonic>DMEA</mnemonic><unit>m</unit></logCurveInfo>'
                          '<logCurveInfo uid="ROPA"><mnemonic>ROPA</mnemonic><unit>m/h</unit></logCurveInfo>'
                          '</log></logs>')
    original = port.get_from_store
    port.get_from_store = lambda t, q, o="": header if "header-only" in o else original(t, q, o)
    feeder = LogFeeder(port, PROFILE, TARGET, DataObjectCap(100, 1000))
    assert feeder.prepare() == "existing"
    feeder.on_frame({"0110": "149", "0113": "1"}, NOW)
    feeder.on_frame({"0110": "151", "0113": "1"}, NOW)
    assert feeder.pending == 1 and feeder.stats.out_of_order == 1


def test_existing_log_must_have_profile_curves(port):
    port.objects[ObjectType.LOG]["L"] = ("W", "B")
    header = WmlsResponse(WmlsResult(1), '<logs xmlns="http://www.witsml.org/schemas/1series" version="1.4.1.1">'
                          '<log uid="L"><logCurveInfo uid="DMEA"><mnemonic>DMEA</mnemonic></logCurveInfo>'
                          '</log></logs>')
    original = port.get_from_store
    port.get_from_store = lambda t, q, o="": header if "header-only" in o else original(t, q, o)
    with pytest.raises(ValueError) as exc:
        LogFeeder(port, PROFILE, TARGET, DataObjectCap(100, 1000)).prepare()
    assert "ROPA" in str(exc.value)


def test_network_failure_mid_send_keeps_the_batch(port):
    feeder = LogFeeder(port, PROFILE, TARGET, DataObjectCap(100, 1000))
    feeder.prepare()
    feeder.on_frame({"0110": "100", "0113": "1"}, NOW)

    def down(*a, **k):
        raise ConnectionError("red caída")
    original, port.update_in_store = port.update_in_store, down
    with pytest.raises(ConnectionError):
        feeder.send_batch()
    assert feeder.pending == 1
    port.update_in_store = original
    assert feeder.send_batch() == 1


def test_send_batch_raises_wmls_errors_and_keeps_rows(port):
    from features.witsml_transmission.application.errors import WmlsError
    feeder = LogFeeder(port, PROFILE, TARGET, DataObjectCap(100, 1000))
    feeder.prepare()
    feeder.on_frame({"0110": "100", "0113": "1"}, NOW)
    port.fail_next["update"] = WmlsResult(-1056, "fuera de orden")
    with pytest.raises(WmlsError):
        feeder.send_batch()
    assert feeder.pending == 1


def capture(port):
    sent, original = [], port.update_in_store
    port.update_in_store = lambda t, x, o="": (sent.append(x), original(t, x, o))[1]
    return sent


def test_depth_offset_shifts_the_index(port):
    sent = capture(port)
    feeder = LogFeeder(port, PROFILE, TARGET, DataObjectCap(100, 1000), index_offset=10)
    feeder.prepare()
    feeder.on_frame({"0110": "100", "0113": "1"}, NOW)
    feeder.send_batch()
    assert "<data>110,1</data>" in sent[-1]


def test_queue_cap_drops_oldest_and_counts(port):
    sent = capture(port)
    feeder = LogFeeder(port, PROFILE, TARGET, DataObjectCap(100, 1000), max_pending=3)
    feeder.prepare()
    for d in range(100, 105):
        feeder.on_frame({"0110": str(d), "0113": "1"}, NOW)
    assert feeder.pending == 3 and feeder.stats.dropped == 2
    feeder.send_batch()
    assert "<data>102,1</data>" in sent[-1] and "<data>101,1</data>" not in sent[-1]


def test_frames_before_prepare_survive_an_existing_log(port):
    port.objects[ObjectType.LOG]["L"] = ("W", "B")
    header = WmlsResponse(WmlsResult(1), '<logs xmlns="http://www.witsml.org/schemas/1series" version="1.4.1.1">'
                          '<log uid="L"><startIndex uom="m">1</startIndex><endIndex uom="m">100</endIndex>'
                          '<logCurveInfo uid="DMEA"><mnemonic>DMEA</mnemonic><unit>m</unit></logCurveInfo>'
                          '<logCurveInfo uid="ROPA"><mnemonic>ROPA</mnemonic><unit>m/h</unit></logCurveInfo>'
                          '</log></logs>')
    original = port.get_from_store
    port.get_from_store = lambda t, q, o="": header if "header-only" in o else original(t, q, o)
    feeder = LogFeeder(port, PROFILE, TARGET, DataObjectCap(100, 1000))
    for d in ("99", "100", "101"):  # llegan antes de preparar (servidor lento)
        feeder.on_frame({"0110": d, "0113": "1"}, NOW)
    assert feeder.prepare() == "existing"
    assert feeder.pending == 1
    feeder.on_frame({"0110": "100.5", "0113": "1"}, NOW)  # sigue exigiendo avanzar
    assert feeder.pending == 1


def test_existing_log_with_other_units_is_caught_before_sending(port):
    from features.channel_mapping.domain.unit_check import unit_mismatches
    port.objects[ObjectType.LOG]["L"] = ("W", "B")
    header = WmlsResponse(WmlsResult(1), '<logs xmlns="http://www.witsml.org/schemas/1series" version="1.4.1.1">'
                          '<log uid="L"><logCurveInfo uid="DMEA"><mnemonic>DMEA</mnemonic><unit>m</unit></logCurveInfo>'
                          '<logCurveInfo uid="ROPA"><mnemonic>ROPA</mnemonic><unit>ft/h</unit></logCurveInfo>'
                          '</log></logs>')
    original = port.get_from_store
    port.get_from_store = lambda t, q, o="": header if "header-only" in o else original(t, q, o)
    with pytest.raises(ValueError) as exc:
        LogFeeder(port, PROFILE, TARGET, DataObjectCap(100, 1000)).prepare()
    assert unit_mismatches(str(exc.value)) == [("ROPA", "m/h", "ft/h")]


def test_feeder_counts_values_outside_the_valid_range(port):
    p = MappingProfile("p", "depth", "0110", "DMEA", "m", [ChannelMapping("0113", "ROPA", "m/h", valid_max=100)])
    feeder = LogFeeder(port, p, TARGET, DataObjectCap(100, 1000))
    feeder.on_frame({"0110": "1", "0113": "5000"}, NOW)
    assert feeder.stats.out_of_range == 1 and feeder.pending == 1
