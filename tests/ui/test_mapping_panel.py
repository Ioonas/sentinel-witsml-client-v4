

def test_code_cell_tooltip_explains_the_wits_code(panel_env=None):
    import pytest
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    from features.channel_mapping.domain.mapping import ChannelMapping
    from features.channel_mapping.presentation.mapping_panel import MappingPanel
    app = QApplication.instance() or QApplication([])
    panel = MappingPanel.__new__(MappingPanel)  # solo la tabla
    from PySide6.QtWidgets import QTableWidget
    panel.channels = QTableWidget(0, 7)
    MappingPanel._append_row(panel, ChannelMapping("0115", "ROP", "m/h"))
    tip = panel.channels.item(0, 1).toolTip()
    assert "HKLX" in tip and "redefine" in tip
