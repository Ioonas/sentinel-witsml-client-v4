"""Contraste WCAG AA (4.5:1) de los pares de color del tema."""
import pytest

from ui.styles.tokens import DARK, LIGHT


def _lum(hex_color: str) -> float:
    c = [int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def ratio(a: str, b: str) -> float:
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


@pytest.mark.parametrize("p", [DARK, LIGHT], ids=["dark", "light"])
def test_text_pairs_meet_aa(p):
    pairs = [(p.text_primary, p.bg_canvas), (p.text_primary, p.bg_surface), (p.text_secondary, p.bg_surface),
             (p.on_accent, p.accent_primary), (p.on_accent, p.success), (p.on_accent, p.warning),
             (p.on_accent, p.danger), (p.danger_text, p.bg_canvas), (p.danger_text, p.bg_surface),
             (p.danger_text, p.bg_elevated), (p.warning_text, p.bg_canvas), (p.warning_text, p.bg_surface),
             (p.success_text, p.bg_canvas), (p.success_text, p.bg_surface)]
    low = [(a, b, round(ratio(a, b), 2)) for a, b in pairs if ratio(a, b) < 4.5]
    assert not low, low
