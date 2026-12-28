"""Anchos de columna de las tablas principales sobreviven a cerrar y abrir la app."""
import pytest

pytest.importorskip("PySide6")
from features.audit.domain.entry import AuditEntry  # noqa: E402
from features.audit.presentation.audit_panel import AuditPanel  # noqa: E402
from features.channel_mapping.presentation.mapping_panel import MappingPanel  # noqa: E402
from features.transmission.presentation.transmission_panel import TransmissionPanel  # noqa: E402
from tests.ui.test_destinations_ui import world  # noqa: E402,F401
from tests.ui.test_explorer_servers_and_views import catalog_panel  # noqa: E402
from tests.ui.test_large_tables import big  # noqa: E402
from tests.ui.test_wits0_panels import app  # noqa: E402,F401
from ui import layout_memory  # noqa: E402


@pytest.fixture(autouse=True)
def fresh(tmp_path):
    layout_memory.use(tmp_path / "layout.json")
    layout_memory._tracked.clear()
    yield tmp_path / "layout.json"
    layout_memory.use(None)
    layout_memory._tracked.clear()


class FakeLog:
    path = "/tmp/no-existe.jsonl"

    def __init__(self, n=3):
        self.entries = [AuditEntry(time="2026-12-28T10:00:00-06:00", operation="AddToStore", object_type="log",
                                   uid_well="W1", uid_wellbore="B1", uid=f"SWC-TEST-{i}", code=0,
                                   message="ok", detail="", duration_ms=1, server="srv")
                        for i in range(n)]

    def recent(self, limit=0):
        return list(self.entries)

    def archived(self):
        return []

    def subscribe(self, fn):
        pass


def _roundtrip(app, make, header_of, column=1, width=333):
    first = make()
    first.resize(1000, 600)
    first.show()
    app.processEvents()
    header_of(first).resizeSection(column, width)
    layout_memory.save_all()
    layout_memory._tracked.clear()

    second = make()
    second.resize(1000, 600)
    second.show()
    app.processEvents()
    return header_of(second).sectionSize(column)


def test_audit_column_widths_come_back(app, fresh):
    make = lambda: AuditPanel(FakeLog())  # noqa: E731
    assert _roundtrip(app, make, lambda p: p.table.horizontalHeader()) == 333


def test_transmission_channel_widths_come_back(app, world):  # noqa: F811
    make = lambda: big(world)  # noqa: E731
    assert _roundtrip(app, make, lambda p: p.channel_table.horizontalHeader(), column=2) == 333


def test_transmission_destination_widths_come_back(app, world):  # noqa: F811
    make = lambda: TransmissionPanel(world["ctrl"])  # noqa: E731
    assert _roundtrip(app, make, lambda p: p.dest_table.horizontalHeader(), column=1) == 333


def test_mapping_channel_widths_come_back(app, world):  # noqa: F811
    make = lambda: MappingPanel(world["ctrl"])  # noqa: E731
    assert _roundtrip(app, make, lambda p: p.channels.horizontalHeader(), column=1) == 333


def test_the_tables_register_their_headers(app, world):  # noqa: F811
    AuditPanel(FakeLog())
    TransmissionPanel(world["ctrl"])
    MappingPanel(world["ctrl"])
    catalog_panel(app)
    assert {"auditoria.tabla", "transmision.canales", "transmision.destinos", "mapeo.canales",
            "servidor.contenidos"} <= set(layout_memory._tracked)
