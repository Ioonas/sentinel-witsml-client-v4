from features.wits0_ingestion.domain.metrics import StreamMetrics


class Clock:
    t = 0.0

    def __call__(self):
        return self.t


def test_rates_over_the_window():
    c = Clock()
    m = StreamMetrics(c)
    for i in range(20):  # una trama de 100 bytes por segundo durante 20 s
        c.t = float(i)
        m.on_bytes(100)
        m.on_frame()
    s = m.snapshot()
    assert s["frames"] == 20 and s["bytes"] == 2000
    assert abs(s["fps"] - 1.0) < 0.15 and abs(s["kbps"] - 0.1) < 0.02
    assert s["last_age_s"] == 0 and not s["silent"]


def test_silence_after_three_typical_intervals():
    c = Clock()
    m = StreamMetrics(c)
    for i in range(5):
        c.t = i * 2.0  # cada 2 s
        m.on_frame()
    c.t = 8.0 + 5.5  # 5.5 s sin tramas: el umbral es max(5 s, 3 × 2 s) = 6 s
    assert not m.snapshot()["silent"]
    c.t = 8.0 + 6.5
    assert m.snapshot()["silent"] and m.snapshot()["last_age_s"] == 6.5


def test_stopped_source_is_not_silent():
    c = Clock()
    m = StreamMetrics(c)
    m.on_frame()
    m.stop()
    c.t = 100
    assert not m.snapshot()["silent"]


def test_snapshot_reports_typical_interval():
    c = Clock()
    m = StreamMetrics(c)
    for i in range(4):
        c.t = i * 2.0
        m.on_frame()
    assert m.snapshot()["typical_s"] == 2.0
