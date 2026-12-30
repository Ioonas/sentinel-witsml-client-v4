"""Prueba de caracterización de diagnose() y apply_fix().

Congela la salida actual para un conjunto de casos que cubren cada rama de diagnóstico y
cada corrección. Sirve para refactorizar sin cambiar comportamiento: la salida debe ser
idéntica al golden (fixtures/error_fixes_golden.json).

Para regenerar el golden SOLO cuando el cambio de comportamiento sea intencional:
    python -c "import json,tests.unit.test_error_fixes_golden as g; print(json.dumps(g.snapshot(), ensure_ascii=False, indent=1))" > tests/unit/fixtures/error_fixes_golden.json
"""
import json
from dataclasses import asdict
from pathlib import Path

from features.error_fixes.domain.diagnose import ErrorContext, FixResult, apply_fix, diagnose
from features.witsml_transmission.domain import objects as o

NS = 'xmlns="http://www.witsml.org/schemas/1series" version="1.4.1.1"'
GOLDEN = Path(__file__).parent / "fixtures" / "error_fixes_golden.json"


def log(rows, mnemonics=("DMEA", "ROPA"), units=("m", "m/h")):
    return o.log_append_xml("W", "B", "L", list(mnemonics), list(units), [list(r) for r in rows])


def _mudlog_interval():
    return (f'<mudLogs {NS}><mudLog uidWell="W" uidWellbore="B" uid="M"><geologyInterval uid="G1">'
            '<mdTop uom="m">30</mdTop><mdBottom uom="m">20</mdBottom></geologyInterval></mudLog></mudLogs>')


def _log_with_curves(unitlist):
    return (f'<logs {NS}><log uidWell="W" uidWellbore="B" uid="L"><name>x</name>'
            '<logCurveInfo uid="DMEA"><mnemonic>DMEA</mnemonic><unit>m</unit></logCurveInfo>'
            '<logCurveInfo uid="ROPA"><mnemonic>ROPA</mnemonic><unit>m/h</unit></logCurveInfo>'
            f'<logData><mnemonicList>DMEA,ROPA</mnemonicList><unitList>{unitlist}</unitList>'
            '<data>10,1</data><data>12,1</data><data>11,1</data></logData></log></logs>')


def _log_without_curves():
    return (f'<logs {NS}><log uidWell="W" uidWellbore="B" uid="L"><name>x</name>'
            '<logData><mnemonicList>DMEA,ROPA</mnemonicList><unitList>m,ft/h</unitList>'
            '<data>1,2</data></logData></log></logs>')


CASES = [
    ("http_401", ErrorContext("UpdateInStore", "log", 0, "", "", http_status=401)),
    ("http_429", ErrorContext("UpdateInStore", "log", 0, "", "", http_status=429)),
    ("sin_respuesta", ErrorContext("UpdateInStore", "log", 0, "", "", error="ConnectError: sin red")),
    ("fuera_de_orden", ErrorContext("UpdateInStore", "log", -1056, "", log([("100", "1"), ("102", "2"), ("101", "3"), ("102", "4")]))),
    ("columnas_de_mas", ErrorContext("UpdateInStore", "log", -1051, "", log([("100", "1"), ("101", "2", "9"), ("102",)]))),
    ("unidad_desconocida", ErrorContext("UpdateInStore", "log", -443, "", log([("100", "1")], units=("m", "ft/hr")))),
    ("unitlist_desde_curvas", ErrorContext("AddToStore", "log", -452, "", _log_with_curves("m,ft/h"))),
    ("unitlist_sin_curvas", ErrorContext("AddToStore", "log", -452, "", _log_without_curves())),
    ("unitlist_desde_mensaje", ErrorContext("UpdateInStore", "log", -452,
                                            "La unidad de 'ROPA' en unitList ('m/h') no coincide con logCurveInfo ('min/m').",
                                            log([("10", "1"), ("12", "1"), ("11", "1")]))),
    ("intervalo_invertido", ErrorContext("UpdateInStore", "mudLog", -1058, "", _mudlog_interval())),
    ("ya_existe", ErrorContext("AddToStore", "well", -405, "", o.well_xml("W", "Pozo"))),
    ("no_existe_con_cabecera", ErrorContext("UpdateInStore", "well", -433, "", o.well_xml("W", "Pozo"))),
    ("no_existe_sin_cabecera", ErrorContext("UpdateInStore", "log", -433, "", log([("1", "2")]))),
    ("padre_faltante", ErrorContext("AddToStore", "log", -481, "", log([("1", "2")]))),
    ("demasiados_datos", ErrorContext("UpdateInStore", "log", -456, "", log([(str(i), "1") for i in range(25)]))),
    ("opciones_desconocidas", ErrorContext("UpdateInStore", "log", -440, "", log([("1", "2")]), "compressionMethod=gzip;x=1")),
    ("borrado_con_dependientes", ErrorContext("DeleteFromStore", "well", -432, "", "")),
    ("codigo_desconocido", ErrorContext("AddToStore", "log", -9999, "algo", "")),
    ("xml_ilegible", ErrorContext("AddToStore", "log", -1001, "", "<no es xml")),
    ("todo_junto", ErrorContext("UpdateInStore", "log", -1056, "", log([("100", "1"), ("99", "2")], units=("m", "ft/hr")))),
    ("unitlist_y_orden", ErrorContext("UpdateInStore", "log", -452, "", log([("11", "1"), ("12", "1")]))),
]

EXTRA_FIX_RUNS = {"todo_junto": ["all"], "unitlist_y_orden": ["all"], "demasiados_datos": ["split"]}


def _diag(d):
    return {
        "code": d.code, "title": d.title, "explanation": d.explanation, "findings": d.findings,
        "fixes": [{"id": f.id, "label": f.label, "description": f.description} for f in d.fixes],
    }


def _run(fix_id, ctx, **kw):
    try:
        return asdict(apply_fix(fix_id, ctx, **kw))
    except Exception as exc:  # el golden también congela los errores esperados
        return {"error": type(exc).__name__, "message": str(exc)}


def snapshot():
    out = {}
    for name, ctx in CASES:
        d = diagnose(ctx)
        fixes = {}
        ids = [f.id for f in d.fixes] + EXTRA_FIX_RUNS.get(name, [])
        for fid in dict.fromkeys(ids):
            kw = {"max_nodes": 10} if fid == "split" else {}
            fixes[fid] = _run(fid, ctx, **kw)
        out[name] = {"diagnosis": _diag(d), "fixes": fixes}
    return out


def test_diagnosis_and_fixes_match_the_golden_output():
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    current = json.loads(json.dumps(snapshot(), ensure_ascii=False))
    assert current.keys() == golden.keys()
    for name in golden:
        assert current[name] == golden[name], f"cambió el comportamiento en el caso «{name}»"


def test_golden_covers_every_fix_id_in_the_module():
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    seen = {fid for case in golden.values() for fid in case["fixes"]}
    expected = {"sort_rows", "drop_bad_rows", "replace_units", "rebuild_unitlist", "swap_top_bottom",
                "send_as_update", "send_as_add", "create_parents", "split", "drop_options", "all"}
    assert expected <= seen, f"faltan correcciones en el golden: {expected - seen}"


def test_golden_records_the_error_paths_too():
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert golden["xml_ilegible"]["diagnosis"]["findings"] == [
        "El XML guardado no se puede leer; solo se muestra la explicación."]
    assert "-9999" in golden["codigo_desconocido"]["diagnosis"]["title"]
    # L8-02: el aviso de -432 aparece también sin XML (un borrado no trae XML).
    borrado = golden["borrado_con_dependientes"]["diagnosis"]
    assert borrado["title"] == "Tiene objetos que dependen de él"
    assert any("Borra primero" in f for f in borrado["findings"])
