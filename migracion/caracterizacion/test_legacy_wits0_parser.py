"""Caracterización del parser WITS0 del cliente viejo."""
from features.wits0_ingestion.domain.parser import Wits0Parser as P


def test_frame_with_delimiters_is_decoded():
    assert P.parse_packet("&&\r\n0110 1234.5\r\n0113 5\r\n!!") == {"0110": "1234.5", "0113": "5"}


def test_empty_frame_gives_empty_dict():
    assert P.parse_packet("") == {}


def test_short_lines_are_ignored():
    assert P.parse_packet("01\r\n0110 9") == {"0110": "9"}


def test_codes_with_fewer_digits_are_not_normalized():
    # Hallazgo Q: un código de 3 dígitos seguido de espacio no se rellena; queda "110 ".
    assert P.parse_packet("110 3") == {"110 ": "3"}


def test_duplicate_codes_keep_the_last_value_silently():
    # Hallazgo: un código repetido en la trama se sobrescribe sin aviso.
    assert P.parse_packet("0110 1\r\n0110 2") == {"0110": "2"}


def test_aliases_match_parse_packet():
    frame = "&&\r\n0110 1\r\n!!"
    assert P.parse_frame(frame) == P.parse(frame) == P.parse_packet(frame)
