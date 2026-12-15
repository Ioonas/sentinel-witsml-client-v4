import os

from features.wits0_ingestion.domain.link_check import link_report

FRAME = b"&&\r\n0110 100\r\n0113 5\r\n!!\r\n"


def test_no_data():
    r = link_report([], 5)
    assert r.verdict == "no_data" and "no llegó ningún dato" in r.message.lower()


def test_bytes_without_frames_suggest_speed_and_format():
    r = link_report([os.urandom(400)], 5)
    assert r.verdict == "no_frames" and r.bytes == 400 and r.frames == 0
    assert "velocidad" in r.message and "formato" in r.message


def test_good_frames():
    r = link_report([b"basura", FRAME, FRAME.replace(b"0113", b"0121")], 5)
    assert r.verdict == "ok" and r.frames == 2
    assert r.codes == ["0110", "0113", "0121"]
    assert 0 < r.garbage_pct < 20
    assert "2 tramas" in r.message and "0.4 por segundo" in r.message
