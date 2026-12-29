"""Auditoría L1 · Transmisión: pruebas de los hallazgos del lote."""
import statistics

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QHeaderView  # noqa: E402
from features.transmission.presentation.transmission_panel import (  # noqa: E402
    COL_SEND, COL_TREND, COL_VALUE, TransmissionPanel,
)
from features.wits0_ingestion.domain.sources import SourceConfig, TransportKind  # noqa: E402
from features.wits0_ingestion.presentation.sources_panel import SourcesPanel  # noqa: E402
from tests.ui.test_destinations_ui import PRINCIPAL, source, world  # noqa: E402,F401
from tests.ui.test_large_tables import CODES, N, big, timed  # noqa: E402
from tests.ui.test_wits0_panels import app  # noqa: E402,F401
from ui import layout_memory  # noqa: E402
from ui.empty_state import EmptyState  # noqa: E402
from ui.styles.theme import stylesheet  # noqa: E402
from ui.styles.tokens import DARK, LIGHT  # noqa: E402

LONG_NAME = "Equipo de respaldo con nombre largo de prueba"


def shown(w, width=1280, height=720):
    w["ctrl"].save_source(source(PRINCIPAL))
    p = TransmissionPanel(w["ctrl"])
    p.resize(width, height)
    p.show()
    assert (p.width(), p.height()) == (width, height)
    p.select("Equipo")
    w["app"].processEvents()
    return p


def trend_share(p):
    t = p.channel_table
    return t.columnWidth(COL_TREND) / t.viewport().width()


@pytest.mark.parametrize("width,height", [(1280, 720), (1920, 1080)])
def test_trend_column_does_not_take_empty_space(world, width, height):
    p = shown(world, width, height)
    assert p.channel_table.rowCount() > 0
    assert trend_share(p) <= 1 / 3


def test_trend_column_saved_as_stretched_does_not_come_back_wide(world, tmp_path):
    """Un layout.json guardado cuando la columna se estiraba no debe devolver el hueco."""
    layout_memory.use(tmp_path / "layout.json")
    layout_memory._tracked.clear()
    try:
        old = shown(world, 1920, 1080)
        old.channel_table.horizontalHeader().setSectionResizeMode(COL_TREND, QHeaderView.ResizeMode.Stretch)
        world["app"].processEvents()
        layout_memory.save_all()
        layout_memory._tracked.clear()
        assert trend_share(shown(world, 1920, 1080)) <= 1 / 3
    finally:
        layout_memory.use(None)
        layout_memory._tracked.clear()


def median_ms(w, action):
    """Mediana de 5 ejecuciones, incluido el repintado pendiente."""
    return statistics.median(timed(w["app"], lambda: action(i)) for i in range(5)) * 1000


def test_each_action_with_200_channels_takes_under_100_ms(world):
    w = world
    p = big(w)
    w["ctrl"].save_source(SourceConfig("Segundo", TransportKind.UDP, port=1155, profile_name="Grande",
                                       destinations=[PRINCIPAL]))
    p.select("Equipo")
    frames = [{code: str(i) for code in CODES} for i in range(10)]
    for name in ("Equipo", "Segundo"):  # con historial de tendencia, como en operación
        for frame in frames:
            w["ctrl"].frame.emit(name, frame)
    w["app"].processEvents()
    names = [p.sources.item(r).data(Qt.ItemDataRole.UserRole) for r in range(p.sources.count())]
    rows = [names.index("Segundo"), names.index("Equipo")]

    def switch_to(i):
        p.sources.setCurrentRow(rows[i % 2])
        expected = "Segundo" if i % 2 == 0 else "Equipo"
        assert p.selected() == expected and p.channel_table.rowCount() == N

    switch = median_ms(w, switch_to)
    states = (Qt.CheckState.Unchecked, Qt.CheckState.Checked)
    toggle = median_ms(w, lambda i: p.channel_table.item(5, COL_SEND).setCheckState(states[i % 2]))
    assert p.channel_table.item(5, COL_SEND).checkState() == Qt.CheckState.Unchecked
    live = median_ms(w, lambda i: w["ctrl"].frame.emit("Segundo", frames[i]))
    assert p.channel_table.item(5, COL_VALUE).text() == "4"

    check_all = median_ms(w, lambda i: p.check_all() if i % 2 == 0 else p.check_none())
    assert switch < 100 and toggle < 100 and live < 100 and check_all < 100


@pytest.mark.parametrize("palette", [DARK, LIGHT], ids=["oscuro", "claro"])
@pytest.mark.parametrize("panel_class,second_line", [(SourcesPanel, "TCP (conectarse al equipo)"),
                                                     (TransmissionPanel, "Depth_RN → 1 destino")])
def test_long_source_name_is_in_the_tooltip_and_hides_nothing(world, panel_class, second_line, palette):
    w = world
    w["app"].setStyleSheet(stylesheet(palette, base_pt=10))  # con el tema, como en la app
    try:
        w["ctrl"].save_source(SourceConfig(LONG_NAME, TransportKind.TCP_CLIENT, host="equipo", port=1153,
                                           profile_name="Depth_RN", destinations=[PRINCIPAL]))
        p = panel_class(w["ctrl"])
        p.resize(1046, 720)  # ancho real del contenido: 1280 menos la barra lateral
        p.show()
        w["app"].processEvents()
        item = p.sources.item(0)
        tip = item.toolTip().split("\n")
        assert tip[0] == LONG_NAME and "TCP (conectarse al equipo)" in tip
        assert item.text().split("\n")[1].strip().startswith(second_line)
        rect = p.sources.visualItemRect(item)
        needed = p.sources.fontMetrics().boundingRect(
            0, 0, rect.width() - 12, 10_000, Qt.TextFlag.TextWordWrap, item.text()).height()  # 6 px de relleno por lado
        assert needed <= rect.height()  # el nombre partido no empuja la segunda línea fuera del elemento
        assert p.sources.horizontalScrollBar().maximum() == 0  # ni desbordamiento horizontal
        assert w["ctrl"].sources[0].name == LONG_NAME
    finally:
        w["app"].setStyleSheet("")


def test_source_without_profile_shows_next_step_instead_of_empty_channel_table(world):
    w = world
    w["ctrl"].save_source(SourceConfig("Sin mapeo", TransportKind.UDP, port=1155))
    p = shown(w)

    def next_step_states():
        return [e for e in p.tabs.widget(0).findChildren(EmptyState)
                if e.isVisible() and "Elige un perfil en Mapeo de canales" in e.text()]

    assert p.channel_table.isVisible() and not next_step_states()  # con perfil: la tabla
    p.select("Sin mapeo")
    w["app"].processEvents()
    assert not p.channel_table.isVisible()
    assert len(next_step_states()) == 1
    p.select("Equipo")
    w["app"].processEvents()
    assert p.channel_table.isVisible() and not next_step_states()


def test_without_profile_the_channels_tab_comes_forward_and_the_tab_bar_stays_usable(world):
    w = world
    w["ctrl"].save_source(SourceConfig("Sin mapeo", TransportKind.UDP, port=1155))
    p = shown(w)

    def step_visible():
        w["app"].processEvents()
        return p.tabs.currentIndex() == 0 and p.no_profile.isVisible()

    p.tabs.setCurrentIndex(1)
    p.select("Sin mapeo")
    assert step_visible()
    assert p.tabs.tabBar().isEnabled() and p.tabs.isTabEnabled(1)
    p.tabs.setCurrentIndex(1)
    p._show()  # un refresco de la misma fuente no le quita al usuario la pestaña que eligió
    assert p.tabs.currentIndex() == 1
    assert not p.add_dest_btn.isEnabled()  # sin perfil los destinos siguen bloqueados

    p.select("Equipo")  # perfil quitado y puesto sobre la fuente ya elegida
    p.tabs.setCurrentIndex(1)
    combo = p.cards["mapeo"].combo
    combo.setCurrentIndex(combo.findData(""))
    assert step_visible()
    combo.setCurrentIndex(combo.findData("Depth_RN"))
    w["app"].processEvents()
    assert p.channel_table.isVisible() and not p.no_profile.isVisible() and p.add_dest_btn.isEnabled()


@pytest.mark.parametrize("base_pt", [10, 12])
def test_detail_is_not_clipped_at_the_real_content_width(world, base_pt):
    w = world
    w["app"].setStyleSheet(stylesheet(DARK, base_pt=base_pt))  # con el tema, como en la app
    try:
        p = shown(w, 1046, 720)  # 1280 menos la barra lateral
        w["app"].processEvents()
        assert p.width() == 1046
        assert p.detail.width() <= p.detail_scroll.viewport().width()
    finally:
        w["app"].setStyleSheet("")


def test_duplicate_without_profile_stays_on_canales_with_next_step(world, monkeypatch):
    from PySide6.QtWidgets import QInputDialog
    w = world
    w["ctrl"].save_source(SourceConfig("Sin mapeo", TransportKind.UDP, port=1155))
    p = TransmissionPanel(w["ctrl"])
    p.resize(1280, 720)
    p.show()
    p.select("Sin mapeo")
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("Sin mapeo copia", True))
    p.duplicate()
    w["app"].processEvents()
    assert p.selected() == "Sin mapeo copia"
    assert p.tabs.currentIndex() == 0  # sin perfil se queda en Canales, con el paso siguiente
    assert p.next_step.isVisibleTo(p)


def test_operator_width_survives_restart_and_layout_file_is_written(world, tmp_path):
    layout_memory.use(tmp_path / "layout.json")
    layout_memory._tracked.clear()
    try:
        old = shown(world, 1920, 1080)
        hh = old.channel_table.horizontalHeader()
        hh.resizeSection(COL_TREND, 210)  # única columna de Canales que el operador puede ajustar
        world["app"].processEvents()
        layout_memory.save_all()
        assert (tmp_path / "layout.json").exists()
        layout_memory._tracked.clear()
        new = shown(world, 1920, 1080)
        assert new.channel_table.horizontalHeader().sectionSize(COL_TREND) == 210
    finally:
        layout_memory.use(None)
        layout_memory._tracked.clear()


@pytest.mark.parametrize("base_pt", [12, 14])
def test_canales_toolbar_fits_when_the_splitter_narrows_it(world, base_pt):
    from PySide6.QtWidgets import QSplitter
    w = world
    w["app"].setStyleSheet(stylesheet(DARK, base_pt=base_pt))
    try:
        p = shown(w, 1280, 720)
        split = p.findChildren(QSplitter)[0]
        split.setSizes([500, split.width() - 500])
        w["app"].processEvents()
        w["app"].processEvents()
        page = p.tabs.widget(0)
        assert page.minimumSizeHint().width() <= p.detail_scroll.viewport().width()
    finally:
        w["app"].setStyleSheet("")


def test_trend_column_leaves_no_gap_to_the_right(world):
    p = shown(world, 1920, 1080)
    hh = p.channel_table.horizontalHeader()
    assert hh.length() >= p.channel_table.viewport().width() - 2


@pytest.mark.parametrize("base_pt", [10, 12])
def test_detail_stays_inside_the_viewport_when_the_splitter_narrows_it(world, base_pt):
    # Al mover el divisor el panel no cambia de tamaño, así que las tarjetas no se reflowaban:
    # el detalle seguía con cuatro columnas y quedaba recortado (la barra horizontal está apagada).
    from PySide6.QtWidgets import QSplitter
    w = world
    w["app"].setStyleSheet(stylesheet(DARK, base_pt=base_pt))
    try:
        p = shown(w, 1280, 720)
        split = p.findChildren(QSplitter)[0]
        total = split.width()
        split.setSizes([500, total - 500])  # panel derecho estrecho
        w["app"].processEvents()
        w["app"].processEvents()
        assert p.detail.width() <= p.detail_scroll.viewport().width()
    finally:
        w["app"].setStyleSheet("")
