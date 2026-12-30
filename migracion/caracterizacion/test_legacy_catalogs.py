"""Caracterización de catalogs y validación de mnemónicos del cliente viejo."""
from features.channel_mapping.domain import catalogs as c


def test_mnemonic_with_forbidden_character_is_rejected():
    ok, cleaned, message = c.sanitize_mnemonic("ROP A/1")
    assert ok is False and cleaned == "ROP A/1" and "/" in message


def test_valid_mnemonic_is_accepted_without_message():
    assert c.sanitize_mnemonic("TVD") == (True, "TVD", "")


def test_empty_mnemonic_is_rejected():
    ok, _, message = c.sanitize_mnemonic("")
    assert ok is False and "vacío" in message


def test_time_channel_detection_uses_the_wits0_code():
    assert c.is_time_channel("0119") is True
    assert c.is_time_channel("0113") is False


def test_unknown_code_gets_the_custom_description():
    assert c.get_mnemonic_description("0113").startswith("Mnemónico personalizado")
