"""Aviso al operador cuando un código WITS0 aparece repetido en una trama."""
from features.wits0_ingestion.application.pipeline import Pipeline
from features.wits0_ingestion.domain.frames import FrameAssembler


def test_drain_returns_one_warning_per_repeated_code_and_clears():
    asm = FrameAssembler()
    asm.feed(b"&&\n0108 1\n0108 2\n0110 3\n0110 4\n!!")
    assert asm.drain_warnings() == [
        "código 0108 repetido en la trama; descartado",
        "código 0110 repetido en la trama; descartado",
    ]
    assert asm.drain_warnings() == []


class _NoTransport:
    def start(self, *a, **k):
        pass

    def stop(self):
        pass


def test_pipeline_reports_repeated_codes_through_on_warning():
    received = []
    pipeline = Pipeline(_NoTransport(), on_warning=received.append)
    pipeline._bytes(b"&&\n0108 1\n0108 2\n0110 3\n!!")
    assert received == ["código 0108 repetido en la trama; descartado"]


def test_pipeline_is_silent_for_clean_frames():
    received = []
    pipeline = Pipeline(_NoTransport(), on_warning=received.append)
    pipeline._bytes(b"&&\n0108 1\n0110 3\n!!")
    assert received == []
