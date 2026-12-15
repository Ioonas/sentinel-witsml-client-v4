"""
Lectura de surveys desde archivo: XLSX/XLSM, CSV/TXT y XML WITSML 1.4.1.1.

Sin dependencias nuevas: un XLSX es un ZIP con XML, que se lee con zipfile y lxml.
Todo XML se lee sin red y sin entidades. Las columnas se reconocen por alias en
español e inglés y la unidad sale de la cabecera («MD (ft)», «Inc [rad]»).
"""
import csv
import io
import math
import posixpath
import re
import unicodedata
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from lxml import etree

from features.witsml_transmission.domain.survey import M_PER_FT, SurveyRow

_PARSER = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False)
_NS_MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_NS_REL_DOC = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_HEADER_SCAN_ROWS = 40

_ALIASES: Dict[str, Tuple[str, ...]] = {
    "md": ("md", "measured depth", "profundidad medida", "prof medida", "depth", "prof", "profundidad", "mdepth"),
    "incl": ("inc", "incl", "inclination", "inclinacion", "angle", "angulo", "inclin"),
    "azi": ("azi", "azm", "az", "azimuth", "azimut", "azimutal", "direccion", "azimuth corrected"),
    "tvd": ("tvd", "true vertical depth", "profundidad vertical", "profundidad vertical verdadera", "pvv"),
    "ns": ("ns", "n/s", "n s", "+n/-s", "n-s", "north", "northing", "norte", "norte/sur", "disp ns", "dispns", "nort"),
    "ew": ("ew", "e/w", "e w", "+e/-w", "e-w", "east", "easting", "este", "este/oeste", "disp ew", "dispew"),
    "vsec": ("vs", "vsec", "v sec", "vert sect", "vertical section", "seccion vertical", "sec vert"),
    "dls": ("dls", "dleg", "dogleg", "dogleg severity", "severidad dogleg", "severidad de dogleg"),
    "type_station": ("tipo", "type", "station type", "tipo de estacion", "tipo estacion", "typetrajstation"),
}
_LENGTH_UNITS = {"m": "m", "mts": "m", "metros": "m", "meters": "m", "metres": "m",
                 "ft": "ft", "feet": "ft", "pies": "ft", "'": "ft"}


class SurveyFileError(ValueError):
    """El archivo no se pudo leer como survey; el mensaje se muestra al usuario."""


@dataclass
class SurveyImport:
    rows: List[SurveyRow]
    length_uom: str
    source: str = ""
    notes: List[str] = field(default_factory=list)


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", text.replace("_", " ")).strip()


def _split_header(cell: str) -> Tuple[str, str]:
    """«Profundidad medida (ft)» → ('profundidad medida', 'ft')."""
    raw = str(cell).strip()
    m = re.match(r"^(.*?)[\s]*[\(\[]\s*([^\)\]]*)\s*[\)\]]\s*$", raw)
    if m:
        return _plain(m.group(1)), m.group(2).strip()
    return _plain(raw), ""


def _field(name: str) -> Optional[str]:
    for key, aliases in _ALIASES.items():
        if name in aliases:
            return key
    return None


def _number(text) -> Optional[float]:
    if text is None:
        return None
    s = str(text).strip().replace(" ", "").replace(" ", "")
    if not s:
        return None
    if s.count(",") == 1 and "." not in s:  # coma decimal
        s = s.replace(",", ".")
    try:
        value = float(s)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def _angle_factor(unit: str) -> float:
    u = _plain(unit)
    return math.degrees(1) if u in ("rad", "radianes", "radians") else 1.0


def _length_unit(unit: str) -> Optional[str]:
    return _LENGTH_UNITS.get(_plain(unit)) if unit else None


def _from_table(table: Sequence[Sequence[str]], source: str) -> Optional[SurveyImport]:
    """Busca la cabecera en las primeras filas; None si la tabla no parece un survey."""
    for h, header in enumerate(table[:_HEADER_SCAN_ROWS]):
        cols: Dict[str, Tuple[int, str]] = {}
        for i, cell in enumerate(header):
            name, unit = _split_header(cell)
            key = _field(name)
            if key and key not in cols:
                cols[key] = (i, unit)
        if {"md", "incl", "azi"} <= set(cols):
            return _rows(table[h + 1:], cols, source, h + 1)
    return None


def _rows(body: Sequence[Sequence[str]], cols: Dict[str, Tuple[int, str]], source: str,
          first_line: int) -> SurveyImport:
    notes: List[str] = []
    length = _length_unit(cols["md"][1])
    if length is None:
        length = "m"
        notes.append("La cabecera de MD no indica unidad: se asume m.")
    angle_notes = set()
    rows: List[SurveyRow] = []

    def get(row, key):
        if key not in cols or cols[key][0] >= len(row):
            return None
        return row[cols[key][0]]

    for n, row in enumerate(body, start=first_line + 1):
        if not any(str(c).strip() for c in row if c is not None):
            continue
        md, incl, azi = (_number(get(row, k)) for k in ("md", "incl", "azi"))
        if md is None or incl is None or azi is None:
            label = next((str(c).strip() for c in row if c is not None and str(c).strip()), "")
            notes.append(f"Fila {n} omitida («{label[:30]}»): falta MD, inclinación o azimut numérico.")
            continue
        r = SurveyRow(md, incl * _angle_factor(cols["incl"][1]), azi * _angle_factor(cols["azi"][1]))
        for key in ("incl", "azi"):
            if _angle_factor(cols[key][1]) != 1.0:
                angle_notes.add(key)
        for key in ("tvd", "ns", "ew", "vsec"):
            value = _number(get(row, key))
            if value is not None:
                unit = _length_unit(cols[key][1]) or length
                if unit != length:  # se lleva a la unidad de la MD
                    value = value * M_PER_FT if unit == "ft" else value / M_PER_FT
                setattr(r, key, value)
        dls = _number(get(row, "dls"))
        if dls is not None:
            r.dls = _dls_to(dls, cols["dls"][1], length)
        kind = get(row, "type_station")
        r.type_station = str(kind).strip() if kind is not None else ""
        rows.append(r)
    if angle_notes:
        notes.append("Los ángulos venían en radianes y se convirtieron a grados.")
    return SurveyImport(rows, length, source, notes)


def _dls_to(value: float, unit: str, length: str) -> float:
    """DLS a dega/30m (m) o dega/100ft (ft) según la unidad de la cabecera, si la trae."""
    u = _plain(unit).replace(" ", "")
    per_100ft = "100ft" in u or "100'" in u
    per_30m = "30m" in u
    if length == "m" and per_100ft:
        return value * 30 / (100 * M_PER_FT)
    if length == "ft" and per_30m:
        return value * (100 * M_PER_FT) / 30
    return value


# ---- XLSX ------------------------------------------------------------------------

def _xml(data: bytes):
    try:
        return etree.fromstring(data, _PARSER)
    except etree.XMLSyntaxError as exc:
        raise SurveyFileError(f"XML no válido: {exc}") from exc


def _col_index(ref: str) -> int:
    letters = re.match(r"[A-Z]+", ref).group(0)
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n - 1


def _xlsx_tables(path: Path) -> List[Tuple[str, List[List[str]]]]:
    try:
        z = zipfile.ZipFile(path)
    except zipfile.BadZipFile as exc:
        raise SurveyFileError("El archivo no es un libro de Excel válido (.xlsx/.xlsm).") from exc
    with z:
        names = set(z.namelist())
        shared: List[str] = []
        if "xl/sharedStrings.xml" in names:
            for si in _xml(z.read("xl/sharedStrings.xml")).iter(f"{_NS_MAIN}si"):
                shared.append("".join(t.text or "" for t in si.iter(f"{_NS_MAIN}t")))
        rels = {r.get("Id"): r.get("Target") for r in _xml(z.read("xl/_rels/workbook.xml.rels")).iter()
                if r.get("Id")}
        out = []
        for sheet in _xml(z.read("xl/workbook.xml")).iter(f"{_NS_MAIN}sheet"):
            target = rels.get(sheet.get(f"{_NS_REL_DOC}id"), "")
            member = posixpath.normpath(target.lstrip("/") if target.startswith("/") else posixpath.join("xl", target))
            if member not in names:
                continue
            table: List[List[str]] = []
            for row in _xml(z.read(member)).iter(f"{_NS_MAIN}row"):
                cells: Dict[int, str] = {}
                for c in row.iter(f"{_NS_MAIN}c"):
                    kind, v = c.get("t"), c.find(f"{_NS_MAIN}v")
                    if kind == "s" and v is not None:
                        text = shared[int(v.text)]
                    elif kind == "inlineStr":
                        text = "".join(t.text or "" for t in c.iter(f"{_NS_MAIN}t"))
                    else:
                        text = v.text if v is not None and v.text is not None else ""
                    cells[_col_index(c.get("r", "A1"))] = text
                table.append([cells.get(i, "") for i in range(max(cells) + 1)] if cells else [])
            out.append((sheet.get("name", ""), table))
        return out


# ---- CSV / TXT ------------------------------------------------------------------

def _text_table(path: Path) -> List[List[str]]:
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    sample = "\n".join(text.splitlines()[:20])
    delimiter = max(("\t", ";", ","), key=sample.count) if any(d in sample for d in "\t;,") else None
    if delimiter is None:
        return [line.split() for line in text.splitlines()]
    return [list(r) for r in csv.reader(io.StringIO(text), delimiter=delimiter)]


# ---- XML WITSML --------------------------------------------------------------------

def _witsml(path: Path) -> SurveyImport:
    root = _xml(path.read_bytes())
    rows: List[SurveyRow] = []
    length = ""
    angle_rad = False
    local = lambda el: etree.QName(el).localname  # noqa: E731
    for st in root.iter():
        if not isinstance(st.tag, str) or local(st) != "trajectoryStation":
            continue
        values: Dict[str, Tuple[str, str]] = {local(c): ((c.text or "").strip(), c.get("uom", ""))
                                              for c in st if isinstance(c.tag, str)}
        md, incl, azi = (_number(values.get(k, ("", ""))[0]) for k in ("md", "incl", "azi"))
        if md is None or incl is None or azi is None:
            raise SurveyFileError(f"La estación «{st.get('uid', '')}» no trae MD, inclinación y azimut numéricos.")
        length = length or values["md"][1] or "m"
        factor = _angle_factor(values["incl"][1])
        angle_rad = angle_rad or factor != 1.0
        r = SurveyRow(md, incl * factor, azi * _angle_factor(values["azi"][1]), uid=st.get("uid", ""),
                      type_station=values.get("typeTrajStation", ("", ""))[0])
        for key, tag in (("tvd", "tvd"), ("ns", "dispNs"), ("ew", "dispEw"), ("vsec", "vertSect")):
            if tag in values and _number(values[tag][0]) is not None:
                setattr(r, key, _number(values[tag][0]))
        if "dls" in values and _number(values["dls"][0]) is not None:
            r.dls = _dls_to(_number(values["dls"][0]), values["dls"][1], length)
        rows.append(r)
    if not rows:
        raise SurveyFileError("El XML no contiene estaciones de trayectoria (trajectoryStation).")
    notes = ["Los ángulos venían en radianes y se convirtieron a grados."] if angle_rad else []
    return SurveyImport(rows, _length_unit(length) or length, "XML WITSML", notes)


def read_survey(path) -> SurveyImport:
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix not in (".xlsx", ".xlsm", ".csv", ".txt", ".xml"):
        raise SurveyFileError("Usa un archivo en formato Excel (.xlsx, .xlsm), CSV o TXT, o XML WITSML 1.4.1.1.")
    if not path.is_file():
        raise SurveyFileError(f"No se encontró el archivo {path.name}.")
    if suffix == ".xml":
        return _witsml(path)
    tables = _xlsx_tables(path) if suffix in (".xlsx", ".xlsm") else [(path.name, _text_table(path))]
    for name, table in tables:
        found = _from_table(table, name)
        if found is not None:
            if not found.rows:
                raise SurveyFileError(f"La hoja «{name}» tiene la cabecera, pero ninguna fila con datos numéricos.")
            return found
    raise SurveyFileError("No se encontró una cabecera con columnas de MD, inclinación y azimut "
                          f"en {'ninguna hoja del libro' if len(tables) > 1 else 'el archivo'}.")
