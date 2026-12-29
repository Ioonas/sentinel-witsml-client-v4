"""Selección de canales por fuente en Transmisión: lista todos los canales del perfil y guarda la regla D6."""
import pytest

pytest.importorskip("PySide6")
from dataclasses import replace  # noqa: E402

from features.transmission.presentation.transmission_panel import COL_MNEM  # noqa: E402
from tests.ui.test_transmission_panel import checked, make  # noqa: E402
from tests.ui.test_transmission_ctrl import world  # noqa: E402,F401
from tests.ui.test_wits0_panels import app, spin  # noqa: E402,F401


def _with_disabled_channel(c, mnemonic):
    """Marca un canal del perfil Depth_RN como enabled=False, como lo deja un perfil anterior."""
    p = c.profile("Depth_RN")
    channels = [replace(ch, enabled=False) if ch.mnemonic == mnemonic else ch for ch in p.channels]
    c.put_profile(replace(p, channels=channels))
    return next(ch.mnemonic for ch in channels if not ch.enabled)


def _selected(p):
    """Canales marcados sin la curva índice (que siempre va y no cuenta como canal)."""
    index = p.channel_table.item(0, COL_MNEM).text()
    return [m for m in checked(p) if m != index]


def _rows(p):
    t = p.channel_table
    return [t.item(r, COL_MNEM).text() for r in range(1, t.rowCount())]


def test_transmission_lists_every_channel_including_disabled(world):
    c = world["ctrl"]
    off = _with_disabled_channel(c, c.profile("Depth_RN").channels[0].mnemonic)
    c, p = make(world)
    assert off in _rows(p)


def test_disabled_channel_is_unchecked_by_default(world):
    c = world["ctrl"]
    off = _with_disabled_channel(c, c.profile("Depth_RN").channels[0].mnemonic)
    c, p = make(world)
    assert off not in checked(p)
    assert set(_selected(p)) == {ch.mnemonic for ch in c.profile("Depth_RN").channels if ch.enabled}


def test_checking_a_disabled_channel_saves_an_explicit_list(world):
    c = world["ctrl"]
    off = _with_disabled_channel(c, c.profile("Depth_RN").channels[0].mnemonic)
    c, p = make(world)
    p.set_checked(off, True)
    saved = c.source("Equipo").channels
    assert off in saved
    assert set(saved) == set(_selected(p))


def test_marking_exactly_the_default_saves_empty_list(world):
    c = world["ctrl"]
    off = _with_disabled_channel(c, c.profile("Depth_RN").channels[0].mnemonic)
    c, p = make(world)
    p.set_checked(off, True)
    p.set_checked(off, False)
    assert c.source("Equipo").channels == []


def test_summary_counts_every_channel_of_the_profile(world):
    c = world["ctrl"]
    _with_disabled_channel(c, c.profile("Depth_RN").channels[0].mnemonic)
    c, p = make(world)
    total = len(c.profile("Depth_RN").channels)
    on = len(_selected(p))
    assert p.cards["canales"].value.text() == f"{on} de {total} canales"
