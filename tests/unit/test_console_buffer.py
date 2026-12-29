"""Buffer de la pausa de consola: retiene hasta 10 000 líneas y cuenta las omitidas. Sin Qt."""
from features.wits0_ingestion.presentation.console_buffer import CONSOLE_BUFFER_LINES, ConsoleBuffer


def test_limit_is_ten_thousand_lines():
    assert CONSOLE_BUFFER_LINES == 10_000


def test_keeps_everything_under_the_limit_in_order():
    b = ConsoleBuffer(limit=5)
    for i in range(3):
        b.add(i)
    items, omitted = b.drain()
    assert items == [0, 1, 2] and omitted == 0


def test_overflow_keeps_the_newest_and_counts_the_omitted():
    b = ConsoleBuffer(limit=10_000)
    for i in range(25_000):
        b.add(i)
    items, omitted = b.drain()
    assert len(items) == 10_000
    assert items[0] == 15_000 and items[-1] == 24_999
    assert omitted == 15_000


def test_drain_empties_the_buffer_and_resets_the_count():
    b = ConsoleBuffer(limit=2)
    for i in range(5):
        b.add(i)
    b.drain()
    assert len(b) == 0
    items, omitted = b.drain()
    assert items == [] and omitted == 0


def test_clear_discards_without_returning_items():
    b = ConsoleBuffer(limit=2)
    b.add("a")
    b.add("b")
    b.add("c")
    b.clear()
    assert len(b) == 0
    assert b.drain() == ([], 0)
