from features.wits0_ingestion.domain.frames import FrameAssembler, parse_frame


def test_parse_frame_extracts_four_digit_codes():
    frame = "&&\r\n0108123.45\r\n0110 2500.5\r\n0199  1734203400\r\n!!\r\n"
    assert parse_frame(frame) == {"0108": "123.45", "0110": "2500.5", "0199": "1734203400"}


def test_parse_frame_ignores_short_non_numeric_and_empty_value_lines():
    assert parse_frame("&&\nAB\n01\nXX12abc\n0108\n0109-1.5\n!!") == {"0109": "-1.5"}


def test_last_value_wins_for_repeated_code():
    assert parse_frame("&&\n01081\n01082\n!!") == {"0108": "2"}


def test_assembler_handles_fragmented_stream():
    asm = FrameAssembler()
    assert asm.feed(b"&&\r\n0108") == []
    assert asm.feed(b"12.5\r\n01") == []
    frames = asm.feed(b"10 300\r\n!!\r\n&&\r\n01081")
    assert frames == [{"0108": "12.5", "0110": "300"}]
    assert asm.feed(b"3\r\n!!") == [{"0108": "13"}]


def test_assembler_discards_noise_before_frame_start():
    asm = FrameAssembler()
    assert asm.feed(b"basura\r\n!!\r\n&&\r\n0108 5\r\n!!") == [{"0108": "5"}]
    assert asm.stats.discarded_bytes > 0


def test_assembler_limits_buffer_when_end_never_arrives():
    asm = FrameAssembler(max_frame_bytes=64)
    asm.feed(b"&&\r\n" + b"0108 1\r\n" * 50)
    assert len(asm.pending) <= 64 and asm.stats.overflows == 1


def test_assembler_decodes_latin1_bytes():
    assert FrameAssembler().feed("&&\n0108 1\n!!".encode("latin-1")) == [{"0108": "1"}]


def test_stats_count_frames():
    asm = FrameAssembler()
    asm.feed(b"&&\n0108 1\n!!\n&&\n0108 2\n!!")
    assert asm.stats.frames == 2
