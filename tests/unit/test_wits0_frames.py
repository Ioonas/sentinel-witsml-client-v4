from features.wits0_ingestion.domain.frames import FrameAssembler, parse_frame, parse_frame_report


def test_parse_frame_extracts_four_digit_codes():
    frame = "&&\r\n0108123.45\r\n0110 2500.5\r\n0199  1734203400\r\n!!\r\n"
    assert parse_frame(frame) == {"0108": "123.45", "0110": "2500.5", "0199": "1734203400"}


def test_parse_frame_ignores_short_non_numeric_and_empty_value_lines():
    assert parse_frame("&&\nAB\n01\nXX12abc\n0108\n0109-1.5\n!!") == {"0109": "-1.5"}


def test_repeated_code_is_discarded_and_other_codes_are_kept():
    # Un código repetido no tiene valor fiable: se descarta, pero el resto de la trama se conserva.
    assert parse_frame("&&\n01081\n01082\n0110 7\n!!") == {"0110": "7"}


def test_repeated_code_is_reported_with_its_occurrences():
    data, repeated = parse_frame_report("&&\n01081\n01082\n0110 7\n!!")
    assert data == {"0110": "7"}
    assert repeated == {"0108": ["1", "2"]}


def test_assembler_counts_frames_with_repeated_codes():
    asm = FrameAssembler()
    frames = asm.feed(b"&&\n01081\n01082\n0110 7\n!!")
    assert frames == [{"0110": "7"}]
    assert asm.stats.duplicate_codes == 1
    assert asm.stats.duplicate_log == ["código 0108 repetido en la trama; descartado"]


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


def test_duplicate_log_is_bounded_but_counter_keeps_growing():
    from features.wits0_ingestion.domain.frames import MAX_DUPLICATE_LOG
    asm = FrameAssembler()
    for _ in range(MAX_DUPLICATE_LOG + 5):
        asm.feed(b"&&\n0108 1\n0108 2\n!!")
    assert len(asm.stats.duplicate_log) == MAX_DUPLICATE_LOG
    assert asm.stats.duplicate_codes == MAX_DUPLICATE_LOG + 5
