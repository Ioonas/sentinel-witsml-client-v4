import json

from features.audit.adapters.audit_log import AuditLog
from features.audit.domain.entry import summarize_xml, trim_data_rows
from features.witsml_transmission.domain.models import ObjectType

NS = 'xmlns="http://www.witsml.org/schemas/1series" version="1.4.1.1"'


def log_xml(rows):
    data = "".join(f"<data>{1000.5 + i},{i}</data>" for i in range(rows))
    return (f'<logs {NS}><log uidWell="W" uidWellbore="B" uid="L"><name>Tiempo real</name>'
            f'<logData><mnemonicList>DEPT,ROPA</mnemonicList><unitList>m,m/h</unitList>{data}</logData>'
            '</log></logs>')


def test_log_summary_has_name_range_and_curves():
    s = summarize_xml(ObjectType.LOG, log_xml(3))
    assert (s.name, s.index_range, s.curves, s.detail) == ("Tiempo real", "1000.5 → 1002.5", "DEPT,ROPA", "3 filas")


def test_trajectory_summary_uses_md_range():
    xml = (f'<trajectorys {NS}><trajectory uidWell="W" uidWellbore="B" uid="T"><name>Plan</name>'
           '<trajectoryStation uid="S1"><md uom="m">100</md></trajectoryStation>'
           '<trajectoryStation uid="S2"><md uom="m">250.5</md></trajectoryStation></trajectory></trajectorys>')
    s = summarize_xml(ObjectType.TRAJECTORY, xml)
    assert s.index_range == "100 → 250.5 m" and s.name == "Plan"


def test_mudlog_summary_uses_interval_range():
    xml = (f'<mudLogs {NS}><mudLog uidWell="W" uidWellbore="B" uid="M">'
           '<geologyInterval uid="G1"><mdTop uom="m">10</mdTop><mdBottom uom="m">20</mdBottom></geologyInterval>'
           '<geologyInterval uid="G2"><mdTop uom="m">20</mdTop><mdBottom uom="m">35</mdBottom></geologyInterval>'
           '</mudLog></mudLogs>')
    assert summarize_xml(ObjectType.MUDLOG, xml).index_range == "10 → 35 m"


def test_unreadable_xml_still_summarizes():
    s = summarize_xml(ObjectType.LOG, "<logs")
    assert s.detail == "XML no legible" and s.index_range == ""


def test_old_audit_lines_are_read_with_empty_new_fields(tmp_path):
    old = {"time": "2026-12-01T10:00:00-06:00", "operation": "AddToStore", "object_type": "well",
           "uid_well": "", "uid_wellbore": "", "uid": "W1", "code": 1, "message": "", "detail": "",
           "duration_ms": 3, "server": "s"}
    (tmp_path / "audit.jsonl").write_text(json.dumps(old) + "\n", encoding="utf-8")
    e = AuditLog(tmp_path / "audit.jsonl").recent()[0]
    assert e.uid == "W1" and e.correlation_id == "" and e.id == "" and e.http_status == 0


def test_trim_data_rows_keeps_head_and_tail():
    text, omitted = trim_data_rows(log_xml(100))
    assert omitted == 60 and text.count("<data>") == 40
    assert "1000.5,0" in text and "1099.5,99" in text and "60 filas omitidas" in text


def test_trim_data_rows_leaves_small_batches_alone():
    xml = log_xml(30)
    assert trim_data_rows(xml) == (xml, 0)
