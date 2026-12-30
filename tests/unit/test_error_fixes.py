from features.error_fixes.domain.diagnose import ErrorContext, apply_fix, diagnose, diagnose_rows, fix_rows
from features.witsml_transmission.domain import objects as o

NS = 'xmlns="http://www.witsml.org/schemas/1series" version="1.4.1.1"'


def log(rows, mnemonics=("DMEA", "ROPA"), units=("m", "m/h")):
    return o.log_append_xml("W", "B", "L", list(mnemonics), list(units), [list(r) for r in rows])


def ids(d):
    return [f.id for f in d.fixes]


def test_out_of_order_rows_are_found_and_sorted():
    xml = log([("100", "1"), ("102", "2"), ("101", "3"), ("102", "4")])
    d = diagnose(ErrorContext("UpdateInStore", "log", -1056, "fuera de orden", xml))
    assert "ordenadas" in d.title.lower() or "orden" in d.title.lower()
    assert any("101" in f and "102" in f for f in d.findings)
    assert "sort_rows" in ids(d)
    r = apply_fix("sort_rows", d.context)
    assert [x.split(",")[0] for x in __import__("re").findall(r"<data>([^<]+)</data>", r.xml_in)] == ["100", "101", "102"]
    assert "1 fila duplicada" in r.summary and r.operation == "UpdateInStore"


def test_time_index_sorting():
    rows = [("2026-12-15T10:00:02Z", "1"), ("2026-12-15T10:00:01Z", "2")]
    fixed, summary = fix_rows("sort_rows", [list(r) for r in rows], ["TIME", "ROPA"])
    assert [r[0] for r in fixed] == ["2026-12-15T10:00:01Z", "2026-12-15T10:00:02Z"]


def test_rows_with_wrong_column_count():
    xml = log([("100", "1"), ("101", "2", "9"), ("102",)])
    d = diagnose(ErrorContext("UpdateInStore", "log", -1051, "", xml))
    assert any("2 filas" in f for f in d.findings) and "drop_bad_rows" in ids(d)
    r = apply_fix("drop_bad_rows", d.context)
    assert r.xml_in.count("<data>") == 1


def test_units_not_in_dictionary_get_a_suggestion():
    xml = log([("100", "1")], units=("m", "ft/hr"))
    d = diagnose(ErrorContext("UpdateInStore", "log", -443, "", xml))
    assert any("ft/hr" in f and "ft/h" in f for f in d.findings)
    r = apply_fix("replace_units", d.context)
    assert "<unitList>m,ft/h</unitList>" in r.xml_in


def test_unitlist_rebuilt_from_logcurveinfo_in_the_same_xml():
    xml = (f'<logs {NS}><log uidWell="W" uidWellbore="B" uid="L"><name>x</name>'
           '<logCurveInfo uid="DMEA"><mnemonic>DMEA</mnemonic><unit>m</unit></logCurveInfo>'
           '<logCurveInfo uid="ROPA"><mnemonic>ROPA</mnemonic><unit>m/h</unit></logCurveInfo>'
           '<logData><mnemonicList>DMEA,ROPA</mnemonicList><unitList>m,ft/h</unitList>'
           '<data>1,2</data></logData></log></logs>')
    d = diagnose(ErrorContext("AddToStore", "log", -452, "", xml))
    assert "rebuild_unitlist" in ids(d)
    assert "<unitList>m,m/h</unitList>" in apply_fix("rebuild_unitlist", d.context).xml_in


def test_mudlog_top_greater_than_bottom_is_swapped():
    xml = (f'<mudLogs {NS}><mudLog uidWell="W" uidWellbore="B" uid="M"><geologyInterval uid="G1">'
           '<mdTop uom="m">30</mdTop><mdBottom uom="m">20</mdBottom></geologyInterval></mudLog></mudLogs>')
    d = diagnose(ErrorContext("UpdateInStore", "mudLog", -1058, "", xml))
    assert any("G1" in f for f in d.findings)
    r = apply_fix("swap_top_bottom", d.context)
    assert '<mdTop uom="m">20</mdTop>' in r.xml_in and '<mdBottom uom="m">30</mdBottom>' in r.xml_in


def test_exists_and_not_exists_switch_operation():
    xml = o.well_xml("W", "Pozo")
    d = diagnose(ErrorContext("AddToStore", "well", -405, "", xml))
    assert apply_fix("send_as_update", d.context).operation == "UpdateInStore"
    d = diagnose(ErrorContext("UpdateInStore", "well", -433, "", xml))
    assert apply_fix("send_as_add", d.context).operation == "AddToStore"
    # Un lote de datos sin cabecera no se puede dar de alta.
    assert "send_as_add" not in ids(diagnose(ErrorContext("UpdateInStore", "log", -433, "", log([("1", "2")]))))


def test_parent_missing_offers_creating_it():
    xml = log([("1", "2")])
    d = diagnose(ErrorContext("AddToStore", "log", -481, "", xml))
    assert "create_parents" in ids(d) and any("W" in f and "B" in f for f in d.findings)


def test_too_much_data_is_split():
    xml = log([(str(i), "1") for i in range(25)])
    d = diagnose(ErrorContext("UpdateInStore", "log", -456, "", xml))
    r = apply_fix("split", d.context, max_nodes=10)
    assert len(r.batches) == 3 and [b.count("<data>") for b in r.batches] == [10, 10, 5]


def test_unknown_options_are_removed():
    d = diagnose(ErrorContext("UpdateInStore", "log", -440, "", log([("1", "2")]), "compressionMethod=gzip;x=1"))
    assert "drop_options" in ids(d)
    assert apply_fix("drop_options", d.context).options_in == ""


def test_http_and_network_errors_point_to_the_right_action():
    assert "password" in ids(diagnose(ErrorContext("UpdateInStore", "log", 0, "", "", http_status=401)))
    d = diagnose(ErrorContext("UpdateInStore", "log", 0, "", "", error="ConnectError: sin red"))
    assert "red" in d.explanation.lower() and d.fixes == []


def test_unknown_code_uses_the_official_text_and_never_crashes():
    d = diagnose(ErrorContext("AddToStore", "log", -1001, "", "<no es xml"))
    assert d.title and d.explanation and d.fixes == []
    d = diagnose(ErrorContext("AddToStore", "log", -9999, "algo", ""))
    assert "-9999" in d.title


def test_rows_diagnosis_for_the_queue():
    d = diagnose_rows(-1056, "fuera de orden", ["DMEA", "ROPA"], [["5", "1"], ["4", "1"]])
    assert "sort_rows" in ids(d)
    d = diagnose_rows(-1051, "", ["DMEA", "ROPA"], [["5", "1", "x"]])
    assert "drop_bad_rows" in ids(d)


def test_other_problems_are_reported_and_fixed_together():
    xml = log([("100", "1"), ("99", "2")], units=("m", "ft/hr"))
    d = diagnose(ErrorContext("UpdateInStore", "log", -1056, "", xml))
    assert any(f.startswith("Además") and "ft/hr" in f for f in d.findings)
    assert ids(d)[0] == "all"
    r = apply_fix("all", d.context)
    assert "<unitList>m,ft/h</unitList>" in r.xml_in and r.xml_in.index("<data>99,2") < r.xml_in.index("<data>100,1")
    assert "reordenada" in r.summary and "ft/hr → ft/h" in r.summary


def test_unitlist_rebuilt_from_the_server_message():
    msg = "La unidad de 'ROPA' en unitList ('m/h') no coincide con logCurveInfo ('min/m')."
    xml = log([("10", "1"), ("12", "1"), ("11", "1")])
    d = diagnose(ErrorContext("UpdateInStore", "log", -452, msg, xml))
    assert any("ROPA: m/h → min/m" in f for f in d.findings)
    assert ids(d)[0] == "all" and "rebuild_unitlist" in ids(d) and "sort_rows" in ids(d)
    r = apply_fix("all", d.context)
    assert "<unitList>m,min/m</unitList>" in r.xml_in
    assert r.xml_in.index("<data>11,1") < r.xml_in.index("<data>12,1")


def test_unit_mismatch_names_the_curve_and_offers_the_log_units():
    msg = "código -452: unidad de 'SPPA' en unitList ('Pa') no coincide con logCurveInfo ('psi')"
    d = diagnose_rows(-452, msg, ["DMEA", "SPPA"], [["1", "100"]])
    assert "SPPA" in " ".join(d.findings) and "psi" in " ".join(d.findings)
    assert [f.id for f in d.fixes] == ["use_log_units"] and "psi" in d.fixes[0].label


def test_unit_mismatch_between_magnitudes_has_no_automatic_fix():
    msg = "unidad de 'SPPA' en unitList ('Pa') no coincide con logCurveInfo ('m')"
    d = diagnose_rows(-452, msg, ["DMEA", "SPPA"], [["1", "100"]])
    assert d.fixes == [] and "magnitud" in " ".join(d.findings)


def test_dependents_advice_is_shown_even_without_xml():
    # Un borrado no trae XML: el consejo de borrar primero los dependientes debe aparecer igual (L8-02).
    d = diagnose(ErrorContext("DeleteFromStore", "well", -432, "", ""))
    assert any("Borra primero" in f for f in d.findings)
