from pathlib import Path

from features.witsml_transmission.domain.capabilities import parse_capabilities

FIXTURE = Path(__file__).parent.parent / "fixtures" / "getcap_datastore_1_0_3.xml"


def test_parse_datastore_getcap():
    caps = parse_capabilities(FIXTURE.read_text(encoding="utf-8"))
    assert caps.version == "1.0.3"
    assert caps.schema_version == "1.4.1.1" and caps.api_version == "1.4.1"
    assert caps.max_request_latest_values == 500
    assert caps.change_detection_period == 60
    assert caps.growing_timeout == {"log": 3600, "mudLog": 3600, "trajectory": 3600}
    assert caps.supports("WMLS_GetFromStore", "changeLog")
    assert not caps.supports("WMLS_AddToStore", "changeLog")
    for fn in ("WMLS_AddToStore", "WMLS_UpdateInStore", "WMLS_DeleteFromStore"):
        for o in ("well", "wellbore", "log", "mudLog", "trajectory"):
            assert caps.supports(fn, o), (fn, o)
    log = caps.limits("WMLS_GetFromStore", "log")
    assert log.max_data_nodes == 10000 and log.max_data_points is not None
