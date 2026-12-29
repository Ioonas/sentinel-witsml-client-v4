"""Colores de la consola WITS0: función pura, sin Qt (paleta SCADA Dark y su equivalente claro)."""
import pytest

from features.wits0_ingestion.presentation.console_format import COLORS, WARNING_MARK, segments

BG = {"dark": "#0B0F14", "light": "#FFFFFF", "light_canvas": "#F1F3F2"}


def _lum(hex_):
    c = [int(hex_[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def _contrast(a, b):
    hi, lo = sorted((_lum(a), _lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_channel_code_and_value_are_separate_segments():
    assert segments("data", "01081250.00") == [("0108", "channel"), ("1250.00", "data")]


def test_delimiters_are_their_own_role():
    assert segments("data", "&&") == [("&&", "delimiter")]
    assert segments("data", "!!") == [("!!", "delimiter")]


def test_system_lines_use_metadata_role_and_keep_text():
    assert segments("system", "conectando a 10.0.0.5:5000") == [("conectando a 10.0.0.5:5000", "metadata")]


def test_ok_line_uses_ok_role():
    assert segments("ok", "conectado") == [("conectado", "ok")]


def test_warning_and_error_carry_a_marker_not_a_full_line_fill():
    for kind in ("warning", "error"):
        out = segments(kind, "reintentando")
        assert out[0][0].startswith(WARNING_MARK)
        assert {role for _, role in out} == {kind}


def test_unknown_kind_is_rejected():
    with pytest.raises(ValueError):
        segments("bogus", "x")


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_text_roles_meet_aa_contrast_on_console_background(theme):
    backgrounds = [BG["dark"]] if theme == "dark" else [BG["light"], BG["light_canvas"]]
    for role, color in COLORS[theme].items():
        for bg in backgrounds:
            assert _contrast(color, bg) >= 4.5, (theme, role, bg, round(_contrast(color, bg), 2))


def test_status_change_becomes_a_system_line():
    from features.wits0_ingestion.presentation.console_format import status_notice
    assert status_notice("connecting", "10.0.0.5:5000") == ("system", "conectando a 10.0.0.5:5000")
    assert status_notice("connected", "10.0.0.5:5000") == ("ok", "conectado: 10.0.0.5:5000")
    assert status_notice("reconnecting", "el equipo cerró la conexión") == (
        "warning", "reintentando: el equipo cerró la conexión")
    assert status_notice("error", "COM3 no existe")[0] == "error"
    assert status_notice("stopped", "") == ("system", "detenida")


def test_unknown_status_produces_no_line():
    from features.wits0_ingestion.presentation.console_format import status_notice
    assert status_notice("weird", "x") is None
