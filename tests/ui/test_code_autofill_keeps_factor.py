"""Hallazgo 6 de la auditoría: autocompletar el código no debe borrar el factor heredado."""
import pytest

pytest.importorskip("PySide6")

from features.channel_mapping.domain.mapping import ChannelMapping, MappingProfile  # noqa: E402
from features.channel_mapping.presentation import mapping_panel as mp  # noqa: E402
from features.channel_mapping.presentation.mapping_panel import MappingPanel  # noqa: E402
from tests.ui.test_wits0_panels import app, env  # noqa: E402,F401


def test_autofill_from_code_keeps_inherited_factor(env):
    _, _, _, ctrl, _, _ = env
    ctrl.put_profile(MappingProfile("F", "depth", "0110", "DMEA", "m",
                                    [ChannelMapping("", "", "m", factor=2.5)]))
    p = MappingPanel(ctrl)
    p.show_profile("F")
    p.channels.item(0, mp.COL_CODE).setText("0108")  # catálogo completa mnemónico, unidad y descripción
    row = p._read_form().channels[0]
    assert row.code == "0108" and row.mnemonic == "DBTM"
    assert row.factor == 2.5
