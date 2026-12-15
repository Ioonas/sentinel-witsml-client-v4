import pytest

from features.wits0_ingestion.adapters import serial_tools
from features.wits0_ingestion.adapters.serial_tools import PortInfo, SerialUnavailable, detect_serial, serial_ports

FRAME = b"&&\r\n0110 100\r\n0113 5\r\n!!\r\n"


class FakePort:
    def __init__(self, data):
        self.data, self.closed = data, False

    def read(self, n):
        out, self.data = self.data[:n], self.data[n:]
        return out

    def close(self):
        self.closed = True


def test_detection_stops_at_the_first_setting_with_frames():
    tried = []

    def opener(port, baudrate, bytesize, parity, stopbits):
        tried.append((baudrate, bytesize, parity, stopbits))
        good = (baudrate, bytesize, parity, stopbits) == (19200, 8, "N", 1)
        return FakePort(FRAME * 3 if good else bytes(range(200)))

    guess = detect_serial("COM3", opener, seconds_per_try=0.05)
    assert (guess.baudrate, guess.bytesize, guess.parity, guess.stopbits) == (19200, 8, "N", 1)
    assert tried == [(9600, 8, "N", 1), (19200, 8, "N", 1)]
    assert guess.report.frames == 3


def test_detection_without_frames_returns_none():
    assert detect_serial("COM3", lambda *a: FakePort(b""), seconds_per_try=0.01) is None


def test_ports_are_listed_sorted():
    class P:
        def __init__(self, device, description):
            self.device, self.description = device, description
    ports = serial_ports(lister=lambda: [P("COM7", "USB Serial"), P("COM3", "Prolific")])
    assert ports == [PortInfo("COM3", "Prolific"), PortInfo("COM7", "USB Serial")]


def test_missing_pyserial_is_reported(monkeypatch):
    monkeypatch.setattr(serial_tools, "_default_lister", lambda: (_ for _ in ()).throw(ImportError("serial")))
    with pytest.raises(SerialUnavailable, match="pyserial"):
        serial_ports()


def test_full_candidate_list_covers_every_supported_setting_with_common_first():
    from features.wits0_ingestion.adapters.serial_tools import ALL_CANDIDATES, CANDIDATES
    from features.wits0_ingestion.domain.sources import BAUD_RATES
    assert ALL_CANDIDATES[:len(CANDIDATES)] == CANDIDATES
    assert len(ALL_CANDIDATES) == len(set(ALL_CANDIDATES)) == len(BAUD_RATES) * 6
    assert (1200, 7, "O", 1) in ALL_CANDIDATES and (115200, 8, "N", 2) in ALL_CANDIDATES


def test_default_detection_reaches_uncommon_settings():
    def opener(port, baudrate, bytesize, parity, stopbits):
        good = (baudrate, bytesize, parity, stopbits) == (1200, 7, "O", 1)
        return FakePort(FRAME * 2 if good else b"")
    guess = detect_serial("COM3", opener, seconds_per_try=0.001)
    assert (guess.baudrate, guess.bytesize, guess.parity) == (1200, 7, "O")
