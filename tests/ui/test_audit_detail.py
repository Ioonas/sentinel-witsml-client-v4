import csv
import dataclasses

import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication  # noqa: E402

from features.audit.adapters.audit_log import AuditLog  # noqa: E402
from features.audit.adapters.audit_xml_store import AuditXmlStore  # noqa: E402
from features.audit.presentation.audit_panel import AuditPanel  # noqa: E402
from features.audit.presentation.detail_dialog import AuditDetailDialog  # noqa: E402
from tests.unit.test_audit import entry  # noqa: E402
from tests.unit.test_audit_summary import log_xml  # noqa: E402

CORR = "ab1f0e1e-400b-4f4e-a378-b86615ebdb29"


@pytest.fixture
def env(tmp_path):
    return AuditLog(tmp_path / "audit.jsonl"), AuditXmlStore(tmp_path / "audit-xml.jsonl")


def rich(i=0, code=1, **kw):
    return dataclasses.replace(entry(i, code), id=f"id{i}", correlation_id=CORR, http_status=200,
                               index_range="1000.5 → 1099.5", curves="DEPT,ROPA", object_type="log", **kw)


def test_correlation_column_is_short_with_full_tooltip_and_searchable(env):
    log, xml = env
    log.append(rich(1))
    log.append(dataclasses.replace(rich(2), correlation_id="ffff0000-1111"))
    panel = AuditPanel(log, xml_store=xml)
    col = panel.column("Correlación")
    assert panel.table.item(1, col).text() == "ab1f0e1e" and panel.table.item(1, col).toolTip() == CORR
    panel.search.setText("ab1f0e1e-400b")
    assert [r for r in range(panel.table.rowCount()) if not panel.table.isRowHidden(r)] == [1]


def test_csv_has_identification_fields(env, tmp_path):
    log, xml = env
    log.append(rich(1))
    path = tmp_path / "a.csv"
    AuditPanel(log, xml_store=xml).export_to(path)
    rows = list(csv.DictReader(path.open(encoding="utf-8-sig")))
    assert rows[0]["Correlación"] == CORR and rows[0]["HTTP"] == "200"
    assert rows[0]["Rango"] == "1000.5 → 1099.5" and rows[0]["Curvas"] == "DEPT,ROPA"


def test_success_detail_has_facts_but_no_xml(env):
    log, xml = env
    log.append(rich(1))
    dlg = AuditPanel(log, xml_store=xml).open_detail(0)
    assert dlg.tabs is None and "no se guarda" in dlg.note.text()
    assert CORR in dlg.facts_text() and "DEPT,ROPA" in dlg.facts_text()


def test_error_detail_shows_trimmed_request_and_response(env, tmp_path):
    log, xml = env
    xml.put("id1", xml_in=log_xml(100), options_in="", response="<soap><Result>-452</Result></soap>", error="")
    log.append(rich(1, code=-452))
    dlg = AuditPanel(log, xml_store=xml).open_detail(0)
    assert [dlg.tabs.tabText(i) for i in range(dlg.tabs.count())] == ["Enviado", "Respuesta"]
    assert "60 filas omitidas" in dlg.sent.toPlainText() and "-452" in dlg.received.toPlainText()
    out = tmp_path / "enviado.xml"
    dlg.save_xml(out, "sent")
    assert out.read_text(encoding="utf-8").count("<data>") == 100


def test_network_error_detail_explains_missing_response(env):
    log, xml = env
    xml.put("id1", xml_in=log_xml(2), options_in="", response="", error="ConnectError: sin red")
    log.append(rich(1, code=0))
    dlg = AuditPanel(log, xml_store=xml).open_detail(0)
    assert "ConnectError: sin red" in dlg.received.toPlainText()


def test_rotated_error_xml_says_unavailable(env):
    log, xml = env
    log.append(rich(1, code=-452))
    dlg = AuditPanel(log, xml_store=xml).open_detail(0)
    assert dlg.tabs is None and "ya no está disponible" in dlg.note.text()


def test_source_event_detail_is_facts_only(env):
    log, xml = env
    log.append(dataclasses.replace(entry(1, -1), operation="SourceSilent", object_type="fuente WITS0"))
    dlg = AuditPanel(log, xml_store=xml).open_detail(0)
    assert dlg.tabs is None and dlg.note.text() == "" and "Fuente callada" in dlg.facts_text()


def test_copy_correlation_puts_it_on_the_clipboard(env):
    log, xml = env
    log.append(rich(1))
    AuditPanel(log, xml_store=xml).open_detail(0).copy_correlation()
    assert QApplication.clipboard().text() == CORR


def test_dialog_is_never_smaller_than_its_facts(env):
    log, xml = env
    log.append(rich(1))
    dlg = AuditPanel(log, xml_store=xml).open_detail(0)
    f = dlg.font(); f.setPointSizeF(16); dlg.setFont(f)
    dlg.show(); QApplication.processEvents()
    assert dlg.height() >= dlg.layout().minimumSize().height()
    assert dlg.width() >= dlg.layout().minimumSize().width()
    dlg.close()


def test_include_archive_shows_compressed_entries(env):
    from datetime import datetime, timedelta, timezone
    log, xml = env
    old = dataclasses.replace(rich(1), time="2026-10-01T10:00:00-06:00", correlation_id="viejo-1234")
    log.append(old)
    log.compress(7, datetime(2026, 12, 15, tzinfo=timezone(timedelta(hours=-6))))
    panel = AuditPanel(AuditLog(log.path), xml_store=xml)
    assert panel.table.rowCount() == 0
    panel.include_archive.setChecked(True)
    assert panel.table.rowCount() == 1 and panel.entry_at(0).correlation_id == "viejo-1234"


def test_error_detail_offers_fix_and_resends_only_after_confirmation(env):
    import dataclasses as dc
    from features.error_fixes.domain.diagnose import FixResult
    from features.witsml_transmission.domain import objects as o
    log, xml = env
    bad = o.log_append_xml("W", "B", "L", ["DMEA", "ROPA"], ["m", "m/h"], [["2", "1"], ["1", "1"]])
    xml.put("id1", xml_in=bad, options_in="", response="<r>-1056</r>", error="")
    log.append(dc.replace(rich(1, code=-1056), operation="UpdateInStore", server="https://rt/witsml"))

    class Fixer:
        sent = []

        def server_for_url(self, url):
            return "rt"

        def resend(self, url, op, typ, batches, options, done):
            self.sent.append((url, op, typ, batches))
            done((1, ""))
    fixer = Fixer()
    dlg = AuditPanel(log, xml_store=xml, fixer=fixer).open_detail(0)
    assert dlg.diagnosis is not None and "orden" in dlg.diagnosis.title.text().lower()
    assert [b.text() for b in dlg.diagnosis.fix_buttons] == ["Ordenar las filas"]
    dlg.run_fix("sort_rows", confirm=lambda kind, result: False)  # el operador cancela: no se envía nada
    assert fixer.sent == []
    dlg.run_fix("sort_rows", confirm=lambda kind, result: isinstance(result, FixResult))
    url, op, typ, batches = fixer.sent[0]
    assert (url, op, typ) == ("https://rt/witsml", "UpdateInStore", "log")
    assert batches[0].index("<data>1,1</data>") < batches[0].index("<data>2,1</data>")
    assert "aceptó" in dlg.diagnosis.result.text()


def test_rotated_error_still_explains_without_fixes(env):
    log, xml = env
    log.append(rich(1, code=-1056))

    class Fixer:
        def server_for_url(self, url):
            return None
    dlg = AuditPanel(log, xml_store=xml, fixer=Fixer()).open_detail(0)
    assert dlg.diagnosis is not None and dlg.diagnosis.fix_buttons == []
