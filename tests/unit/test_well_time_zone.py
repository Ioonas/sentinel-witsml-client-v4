"""Zona horaria del pozo: se lee del servidor y, si no tiene una, se usa la del equipo."""
import pytest

from features.witsml_transmission.application.well_service import WellService
from features.witsml_transmission.domain.models import WmlsResponse, WmlsResult
from features.witsml_transmission.domain.readers import well_time_zone
from shared.timefmt import parse_offset_minutes
from tests.unit.fakes import FakeWmls


def _well_xml(tz):
    tag = f"<timeZone>{tz}</timeZone>" if tz is not None else ""
    return ('<wells xmlns="http://www.witsml.org/schemas/1series" version="1.4.1.1">'
            f'<well uid="W1"><name>Pozo</name>{tag}</well></wells>')


@pytest.mark.parametrize("text,expected", [
    ("-06:00", -360), ("+05:30", 330), ("+00:00", 0), ("Z", 0),
    ("-12:00", -720), ("+14:00", 840), ("", None), (None, None),
    ("abc", None), ("+25:00", None), ("-06:60", None), ("06:00", None),
])
def test_parse_offset_minutes(text, expected):
    assert parse_offset_minutes(text) == expected


def test_reader_returns_the_well_time_zone():
    assert well_time_zone(_well_xml("-06:00")) == "-06:00"


def test_reader_returns_none_when_the_well_has_no_zone():
    assert well_time_zone(_well_xml(None)) is None
    assert well_time_zone(_well_xml("")) is None


def test_service_reads_the_zone_of_the_well_from_the_server():
    fake = FakeWmls()
    fake.scripted = [WmlsResponse(WmlsResult(1), _well_xml("-05:00"))]
    assert WellService(fake).well_time_zone("W1") == "-05:00"


def _feeder(offset):
    from features.channel_mapping.application.feeder import FeederTarget, LogFeeder
    from features.channel_mapping.domain.mapping import ChannelMapping, MappingProfile, TimeSource
    from features.witsml_transmission.domain.capabilities import DataObjectCap
    profile = MappingProfile("cola", "time", "0106", "TIME", "", [ChannelMapping("0113", "ROPA", "m/h")],
                             time_source=TimeSource.DATE_TIME_CODES, date_code="0105", date_time_utc=False)
    return LogFeeder(FakeWmls(), profile, FeederTarget("W1", "B1", "L1"), DataObjectCap(),
                     utc_offset_minutes=offset)


def test_feeder_converts_wits_local_time_with_the_well_zone():
    from datetime import datetime, timezone
    feeder = _feeder(-360)  # pozo en -06:00
    assert feeder.on_frame({"0105": "261230", "0106": "120000", "0113": "5"},
                           datetime(2026, 12, 30, tzinfo=timezone.utc)) is None
    rows = feeder._batcher.take(0, 0, 2)
    assert rows[0][0] == "2026-12-30T18:00:00.000Z"


# ---- fallback: si la lectura de zona falla, se usa la del equipo y se avisa ----

from features.witsml_transmission.application.well_service import read_well_offset  # noqa: E402
from features.witsml_transmission.application.errors import WmlsError  # noqa: E402


def test_offset_of_a_configured_well():
    offset, problem = read_well_offset(lambda: "-06:00")
    assert (offset, problem) == (-360, None)


def test_well_without_zone_uses_the_machine_zone_without_warning():
    offset, problem = read_well_offset(lambda: None)
    assert (offset, problem) == (None, None)


def test_failed_read_falls_back_to_the_machine_zone_and_reports_the_error():
    def broken():
        raise WmlsError("WMLS_GetFromStore(well)", -1, "el servidor no respondió")
    offset, problem = read_well_offset(broken)
    assert offset is None
    assert isinstance(problem, WmlsError)
    assert "no respondió" in str(problem)


def test_malformed_zone_from_the_server_falls_back_and_reports_it():
    offset, problem = read_well_offset(lambda: "+25:00")
    assert offset is None
    assert isinstance(problem, ValueError)
    assert "+25:00" in str(problem)


@pytest.mark.parametrize("raw", ["GMT", "-06"])
def test_unreadable_zone_text_is_reported_not_silent(raw):
    offset, problem = read_well_offset(lambda: raw)
    assert offset is None and problem is not None
