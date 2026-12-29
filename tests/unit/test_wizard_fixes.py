"""Hallazgos de la auditoría del asistente: índice sugerido, offset inválido y lectura de números."""
from features.channel_mapping.domain.mapping import parse_offset
from features.channel_mapping.domain.wizard import Candidate, from_live, status, suggest_index
from shared.licensing import FixedGate, Module

from tests.unit.test_wizard import INDEX


def test_suggest_index_never_guesses_from_a_moving_length_channel():
    # Sin DMEA, un canal de longitud que sube y baja (DBTM, 0108) no es un índice confiable: no se sugiere.
    cands = from_live({"0108": "100", "0113": "20"})
    assert suggest_index(cands) is None


def test_suggest_index_does_not_take_a_time_code_as_epoch_by_default():
    cands = from_live({"0106": "143000", "0108": "1500"})
    assert suggest_index(cands) is None


def test_suggest_index_takes_dmea_when_present():
    cands = from_live({"0110": "100", "0113": "20"})  # 0110 es DMEA en el catálogo
    assert suggest_index(cands).code == "0110"


def test_invalid_calibration_text_is_an_error_not_zero():
    c = Candidate("0113", "ROPA", "m/h", "m/h", calibration_error="«abc» no es un número.")
    level, why = status(c, [c], INDEX, FixedGate(set(Module)))
    assert level == "error" and "abc" in why


def test_parse_offset_accepts_decimal_comma_and_rejects_non_finite():
    assert parse_offset("1,5") == 1.5
    assert parse_offset("") == 0.0
    assert parse_offset("-2.25") == -2.25
    assert parse_offset("abc") is None
    assert parse_offset("nan") is None
    assert parse_offset("inf") is None
