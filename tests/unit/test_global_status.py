"""Estado global: semáforos WITS0 y WMLS, tramas por segundo y backpressure (sin Qt)."""
from ui.global_status import (ACCUMULATING_S, SILENT_S, backpressure, frames_per_second, last_text,
                              wits0_state, wmls_state)

PAUSED_STATES = ("waiting", "auth", "data_error")


def test_wits0_is_stopped_when_no_source_runs():
    assert wits0_state(running=0, last_age=None, recent_error=False) == "Detenida"


def test_wits0_receiving_when_a_frame_arrived_recently():
    assert wits0_state(running=1, last_age=0.4, recent_error=False) == "Recibiendo"


def test_wits0_without_data_after_silent_threshold():
    assert wits0_state(running=1, last_age=SILENT_S + 1, recent_error=False) == "Sin datos"
    assert wits0_state(running=1, last_age=None, recent_error=False) == "Sin datos"


def test_wits0_shows_error_when_an_error_is_recent():
    assert wits0_state(running=1, last_age=0.4, recent_error=True) == "Error"


def test_wmls_states():
    assert wmls_state(connected=True, error=False) == "Conectado"
    assert wmls_state(connected=False, error=False) == "Sin conexión"
    assert wmls_state(connected=False, error=True) == "Error"


def test_frames_per_second_sums_running_sources():
    metrics = [{"fps": 1.5}, {"fps": 0.5}, None]
    assert frames_per_second(metrics) == 2.0
    assert frames_per_second([]) == 0.0


def test_last_text_reads_the_age_of_the_last_frame():
    assert last_text(0.4) == "último hace 0,4 s"
    assert last_text(None) == "sin datos"


def test_backpressure_is_normal_by_default():
    assert backpressure(["ready"], [(0.0, 5), (10.0, 5)], now=10.0) == "Normal"


def test_backpressure_paused_when_a_destination_waits_on_error():
    for state in PAUSED_STATES:
        assert backpressure([state], [], now=10.0) == "Pausado por error"


def test_backpressure_accumulating_when_queue_grows_for_ten_seconds():
    history = [(0.0, 10), (5.0, 40), (10.0, 90)]
    assert backpressure(["sending"], history, now=10.0) == "Acumulando"


def test_backpressure_accumulating_needs_a_full_window():
    history = [(0.0, 10), (ACCUMULATING_S - 1, 90)]
    assert backpressure(["sending"], history, now=ACCUMULATING_S - 1) == "Normal"


def test_error_outranks_accumulating():
    history = [(0.0, 10), (10.0, 90)]
    assert backpressure(["waiting"], history, now=10.0) == "Pausado por error"
