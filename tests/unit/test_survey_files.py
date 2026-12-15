import zipfile
from xml.sax.saxutils import escape

import pytest

from features.witsml_transmission.adapters.survey_files import SurveyFileError, read_survey


def make_xlsx(path, sheets):
    """XLSX mínimo: {nombre: filas}; textos en sharedStrings, números como celdas numéricas."""
    strings, idx = [], {}

    def sid(text):
        if text not in idx:
            idx[text] = len(strings)
            strings.append(text)
        return idx[text]

    def col(n):
        s = ""
        n += 1
        while n:
            n, r = divmod(n - 1, 26)
            s = chr(65 + r) + s
        return s

    sheet_xml = []
    for rows in sheets.values():
        cells = []
        for r, row in enumerate(rows, start=1):
            cs = []
            for c, v in enumerate(row):
                ref = f"{col(c)}{r}"
                if v is None:
                    continue
                if isinstance(v, (int, float)):
                    cs.append(f'<c r="{ref}"><v>{v}</v></c>')
                else:
                    cs.append(f'<c r="{ref}" t="s"><v>{sid(v)}</v></c>')
            cells.append(f'<row r="{r}">{"".join(cs)}</row>')
        sheet_xml.append('<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                         f'<sheetData>{"".join(cells)}</sheetData></worksheet>')
    names = list(sheets)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
        z.writestr("xl/workbook.xml",
                   '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                   'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
                   + "".join(f'<sheet name="{escape(n)}" sheetId="{i + 1}" r:id="rId{i + 1}"/>' for i, n in enumerate(names))
                   + "</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   + "".join(f'<Relationship Id="rId{i + 1}" Target="worksheets/sheet{i + 1}.xml" '
                             'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet"/>'
                             for i in range(len(names)))
                   + "</Relationships>")
        z.writestr("xl/sharedStrings.xml", '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                   + "".join(f"<si><t>{escape(s)}</t></si>" for s in strings) + "</sst>")
        for i, xml in enumerate(sheet_xml):
            z.writestr(f"xl/worksheets/sheet{i + 1}.xml", xml)
    return path


def test_xlsx_with_title_rows_aliases_and_units(tmp_path):
    path = make_xlsx(tmp_path / "survey.xlsx", {
        "Notas": [["Sin datos"]],
        "Survey": [["Pozo Demo-12 · Survey MWD"], [],
                   ["Profundidad medida (ft)", "Inclinación (°)", "Azimut (°)", "TVD (ft)", "DLS (°/100ft)"],
                   [0, 0, 0, 0, 0], [100, 2.5, 45.5, 99.97, 2.5], ["200", "5", "46", None, None],
                   [None, None, None], ["Total", "", ""]]})
    s = read_survey(path)
    assert s.length_uom == "ft" and s.source == "Survey"
    assert [(r.md, r.incl, r.azi) for r in s.rows] == [(0, 0, 0), (100, 2.5, 45.5), (200, 5, 46)]
    assert s.rows[1].tvd == 99.97 and s.rows[2].tvd is None and s.rows[1].dls == 2.5
    assert any("Total" in n for n in s.notes)


def test_english_headers_default_meters(tmp_path):
    path = make_xlsx(tmp_path / "s.xlsx", {"Sheet1": [["MD", "Inc", "Azi", "N/S", "E/W"], [0, 0, 0, 0, 0],
                                                        [30, 1, 10, 0.25, 0.05]]})
    s = read_survey(path)
    assert s.length_uom == "m" and s.rows[1].ns == 0.25 and s.rows[1].ew == 0.05
    assert any("se asume m" in n for n in s.notes)


def test_csv_with_semicolons_and_decimal_commas(tmp_path):
    path = tmp_path / "s.csv"
    path.write_text("MD [m];INC;AZM;Tipo\n0;0;0;tie in point\n30,5;1,25;180,0;\n", encoding="utf-8")
    s = read_survey(path)
    assert [(r.md, r.incl, r.azi) for r in s.rows] == [(0, 0, 0), (30.5, 1.25, 180.0)]
    assert s.rows[0].type_station == "tie in point"


def test_radians_are_converted_with_a_note(tmp_path):
    path = tmp_path / "s.txt"
    path.write_text("MD (m)\tInc (rad)\tAzi (rad)\n0\t0\t0\n100\t0.5235987756\t3.1415926536\n", encoding="utf-8")
    s = read_survey(path)
    assert s.rows[1].incl == pytest.approx(30) and s.rows[1].azi == pytest.approx(180)
    assert any("radianes" in n for n in s.notes)


def test_witsml_xml(tmp_path):
    path = tmp_path / "t.xml"
    path.write_text(
        '<?xml version="1.0"?><trajectorys xmlns="http://www.witsml.org/schemas/1series" version="1.4.1.1">'
        '<trajectory uidWell="W" uidWellbore="B" uid="T"><name>MWD</name>'
        '<trajectoryStation uid="S1"><typeTrajStation>tie in point</typeTrajStation><md uom="ft">0</md>'
        '<tvd uom="ft">0</tvd><incl uom="dega">0</incl><azi uom="dega">0</azi></trajectoryStation>'
        '<trajectoryStation uid="S2"><typeTrajStation>MWD</typeTrajStation><md uom="ft">95</md>'
        '<incl uom="dega">1.5</incl><azi uom="dega">220</azi><dispNs uom="ft">-0.9</dispNs>'
        '<dls uom="dega/100ft">1.58</dls></trajectoryStation></trajectory></trajectorys>', encoding="utf-8")
    s = read_survey(path)
    assert s.length_uom == "ft" and [r.uid for r in s.rows] == ["S1", "S2"]
    assert s.rows[1].ns == -0.9 and s.rows[1].dls == 1.58 and s.rows[0].type_station == "tie in point"


def test_xml_entities_are_not_expanded(tmp_path):
    path = tmp_path / "evil.xml"
    path.write_text('<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/passwd">]>'
                    '<trajectorys><trajectory><trajectoryStation uid="S1"><md uom="m">&e;</md>'
                    '<incl uom="dega">0</incl><azi uom="dega">0</azi></trajectoryStation></trajectory></trajectorys>')
    with pytest.raises(SurveyFileError):
        read_survey(path)


def test_unrecognized_file_gives_a_clear_error(tmp_path):
    path = make_xlsx(tmp_path / "x.xlsx", {"Hoja": [["Fecha", "Comentario"], ["hoy", "nada"]]})
    with pytest.raises(SurveyFileError, match="MD, inclinación y azimut"):
        read_survey(path)
    with pytest.raises(SurveyFileError, match="formato"):
        read_survey(tmp_path / "x.pdf")


def test_real_excel_file_when_openpyxl_is_available(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Datos"
    ws.append(["Measured Depth (m)", "Inclination (deg)", "Azimuth (deg)"])
    ws.append([0, 0, 0])
    ws.append([150.5, 3.2, 271.4])
    wb.save(tmp_path / "real.xlsx")
    s = read_survey(tmp_path / "real.xlsx")
    assert s.length_uom == "m" and s.rows[1].md == 150.5 and s.rows[1].azi == 271.4
