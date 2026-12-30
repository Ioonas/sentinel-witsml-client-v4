"""Prueba de caracterización de la tabla de destinos de Transmisión (L7-02).

Congela el contenido de cada celda (texto, tooltip, color y estado) y el resumen de la tarjeta
para escenarios representativos. Sirve de red para refactorizar _fill_destination_rows y _show
sin cambiar lo que ve el operador.

Para regenerar el golden SOLO cuando el cambio de comportamiento sea intencional:
    GOLDEN_WRITE=1 QT_QPA_PLATFORM=offscreen python -m pytest -q tests/ui/test_destination_table_golden.py
"""
import json
import os
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt  # noqa: E402

from features.transmission.presentation.transmission_panel import TransmissionPanel  # noqa: E402
from features.wits0_ingestion.domain.destinations import Destination  # noqa: E402
from tests.ui.test_destinations_ui import BACKUP, PRINCIPAL, feed, run, source, world  # noqa: E402,F401
from tests.ui.test_wits0_panels import app, spin  # noqa: E402,F401

GOLDEN = Path(__file__).parent / "fixtures" / "destination_table_golden.json"
INCOMPLETE = Destination("Copia", well="W", wellbore="B", log="")


def snapshot(panel: TransmissionPanel) -> dict:
    t = panel.dest_table
    rows = []
    for r in range(t.rowCount()):
        row = []
        for c in range(t.columnCount()):
            it = t.item(r, c)
            if it is None:
                row.append(None)
                continue
            fg = it.foreground().color().name() if it.foreground().style() != Qt.BrushStyle.NoBrush else None
            row.append({"text": it.text(), "tip": it.toolTip(), "fg": fg,
                        "data": it.data(Qt.ItemDataRole.UserRole)})
        rows.append(row)
    card = panel.cards["destinos"]
    return {"rows": rows, "card": [card.value.text(), card.detail.text()], "selected": t.currentRow()}


def _check(name: str, panel: TransmissionPanel) -> None:
    current = json.loads(json.dumps(snapshot(panel), ensure_ascii=False))
    if os.environ.get("GOLDEN_WRITE"):
        data = json.loads(GOLDEN.read_text(encoding="utf-8")) if GOLDEN.exists() else {}
        data[name] = current
        GOLDEN.parent.mkdir(parents=True, exist_ok=True)
        GOLDEN.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        return
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert current == golden[name], f"cambió la tabla de destinos en el escenario «{name}»"


def test_one_destination_stopped(world):
    w = world
    w["ctrl"].save_source(source(PRINCIPAL))
    panel = TransmissionPanel(w["ctrl"])
    panel.select("Equipo")
    _check("un_destino_parado", panel)


def test_two_destinations_stopped(world):
    w = world
    w["secrets"].put(BACKUP.secret_key, "clave-larga-de-prueba")
    w["ctrl"].save_source(source(PRINCIPAL, BACKUP))
    panel = TransmissionPanel(w["ctrl"])
    panel.select("Equipo")
    _check("dos_destinos_parados", panel)


def test_two_destinations_running(world):
    w = world
    w["secrets"].put(BACKUP.secret_key, "clave-larga-de-prueba")
    w["wmls"].connect_to("https://panel", "u", "p")
    w["ctrl"].save_source(source(PRINCIPAL, BACKUP))
    panel = TransmissionPanel(w["ctrl"])
    panel.select("Equipo")
    panel.start_btn.click()
    spin(w["app"], w["ctrl"], w["wmls"])
    feed(w, 100)
    run(w)
    w["app"].processEvents()
    _check("dos_destinos_corriendo", panel)


def test_incomplete_destination_says_what_is_missing(world):
    w = world
    w["ctrl"].save_source(source(INCOMPLETE))
    panel = TransmissionPanel(w["ctrl"])
    panel.select("Equipo")
    _check("destino_incompleto", panel)
