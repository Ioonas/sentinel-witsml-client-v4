from features.witsml_transmission.domain.explorer import (
    FolderRow, History, breadcrumb, folder_query, parse_folder, short_time)
from features.witsml_transmission.domain.models import ObjectType

NS = 'xmlns="http://www.witsml.org/schemas/1series" version="1.4.1.1"'


def test_queries_ask_only_for_listing_fields():
    t, q = folder_query(("root",))
    assert t == ObjectType.WELL and "<dTimLastChange/>" in q and "<timeZone/>" in q
    t, q = folder_query(("well", "W"))
    assert t == ObjectType.WELLBORE and 'uidWell="W"' in q
    t, q = folder_query(("group", "log", "W", "B"))
    assert t == ObjectType.LOG and "<startIndex" in q and "<objectGrowing/>" in q and "<logData" not in q
    assert folder_query(("wellbore", "W", "B")) is None  # carpetas fijas, sin consulta


def test_parse_wells_and_logs():
    wells = parse_folder(("root",), f'<wells {NS}><well uid="W"><name>Pozo</name><timeZone>-06:00</timeZone>'
                                    '<commonData><dTimLastChange>2026-12-16T16:43:01.2Z</dTimLastChange></commonData>'
                                    '</well></wells>')
    assert wells == [FolderRow("folder", "W", "Pozo", "Pozo", "Zona -06:00", False, "2026-12-16T16:43:01.2Z",
                               ("well", "W"))]
    logs = parse_folder(("group", "log", "W", "B"), f'<logs {NS}><log uidWell="W" uidWellbore="B" uid="L">'
                        '<name>RT</name><objectGrowing>true</objectGrowing><indexType>measured depth</indexType>'
                        '<startIndex uom="m">10</startIndex><endIndex uom="m">2450.5</endIndex></log>'
                        '<log uidWell="W" uidWellbore="B" uid="T"><name>Tiempo</name><indexType>date time</indexType>'
                        '<startDateTimeIndex>2026-12-16T10:00:00Z</startDateTimeIndex>'
                        '<endDateTimeIndex>2026-12-16T11:00:00Z</endDateTimeIndex></log></logs>')
    assert logs[0].range_text == "10 → 2450.5 m" and logs[0].growing and logs[0].kind == "object"
    # hora local del equipo, como en el resto de la interfaz
    assert logs[1].range_text == f"{short_time('2026-12-16T10:00:00Z')} → {short_time('2026-12-16T11:00:00Z')}"
    assert logs[0].type_label == "Log (profundidad)" and logs[1].type_label == "Log (tiempo)"


def test_wellbore_shows_fixed_folders():
    rows = parse_folder(("wellbore", "W", "B"), "")
    assert [r.name for r in rows] == ["Logs", "Trayectorias", "MudLogs"]
    assert rows[0].key == ("group", "log", "W", "B")


def test_unreadable_answer_is_empty_not_a_crash():
    assert parse_folder(("root",), "<wells") == []


def test_history_back_forward_up():
    h = History(("root",))
    h.go(("well", "W"))
    h.go(("wellbore", "W", "B"))
    assert h.back() == ("well", "W") and h.can_forward
    assert h.forward() == ("wellbore", "W", "B")
    h.back()
    h.go(("well", "W2"))  # navegar después de volver borra el futuro
    assert not h.can_forward and h.current == ("well", "W2")
    assert History.parent(("group", "log", "W", "B")) == ("wellbore", "W", "B")
    assert History.parent(("wellbore", "W", "B")) == ("well", "W")
    assert History.parent(("root",)) is None


def test_breadcrumb_uses_names():
    names = {"W": "Pozo 12", "B": "Agujero"}
    crumbs = breadcrumb(("group", "trajectory", "W", "B"), names)
    assert [c[0] for c in crumbs] == ["Servidor", "Pozo 12", "Agujero", "Trayectorias"]
    assert crumbs[2][1] == ("wellbore", "W", "B")


def test_short_time():
    assert short_time("2026-12-16T16:43:01.241801Z").startswith("2026-12-16")
    assert short_time("") == ""
