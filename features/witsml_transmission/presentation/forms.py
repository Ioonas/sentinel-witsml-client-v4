"""
Modelos de formulario para log, trayectoria y mudLog. Validan antes de enviar
con las mismas reglas que aplica el DataStore y los límites de GetCap.
Puros: sin Qt.
"""
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Optional, Sequence

from features.witsml_transmission.domain import objects as o
from features.witsml_transmission.domain import survey
from features.witsml_transmission.domain import units
from features.witsml_transmission.domain.capabilities import DataObjectCap

_SPLIT = re.compile(r"[,;\t]")
# Patrón del tipo timeZone de WITSML 1.4.1.1.
_TIME_ZONE = re.compile(r"^(Z|[+-]([01][0-9]|2[0-3]):[0-5][0-9])$")
_NUMERIC_TYPES = {"double", "float", "long", "int", "short", "byte"}
# El DataStore acepta "unknown" como tipo de la curva índice (decisión del 14-dic-2026).
_INDEX_ANY = "unknown"


def time_zone_error(value: str) -> str:
    if value and not _TIME_ZONE.match(value):
        return "La zona horaria debe ser Z o ±hh:mm (por ejemplo -06:00)."
    return ""


def _unit_error(label: str, uom: str) -> List[str]:
    if units.is_deprecated(uom):
        return [f"{label}: la unidad «{uom}» está deprecada en WITSML 1.4.1.1."]
    if not units.is_valid(uom):
        return [f"{label}: la unidad «{uom}» no está en el diccionario de unidades WITSML."]
    return []


def _length_error(label: str, uom: str) -> List[str]:
    errors = _unit_error(label, uom)
    if not errors and units.quantity(uom) != "length":
        errors.append(f"{label}: la unidad «{uom}» no es de longitud.")
    return errors


def parse_table(text: str) -> List[List[str]]:
    """Filas pegadas desde Excel o CSV. Separadores: coma, punto y coma o tabulador.
    Una primera fila que no empieza con número ni fecha se toma como encabezado."""
    rows = [[c.strip() for c in _SPLIT.split(line)] for line in text.splitlines() if line.strip()]
    if rows and not (_is_number(rows[0][0]) or _is_time(rows[0][0])):
        rows = rows[1:]
    return rows


def _is_number(value: str) -> bool:
    try:
        float(value)
        return True
    except ValueError:
        return False


def _is_time(value: str) -> bool:
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
        return "T" in value
    except ValueError:
        return False


def _uid_errors(uid: str, name: str) -> List[str]:
    errors = []
    if not uid or " " in uid or len(uid) > 64:
        errors.append("El UID es obligatorio, sin espacios y de hasta 64 caracteres.")
    if not name.strip():
        errors.append("El nombre es obligatorio.")
    return errors


def _nodes_error(count: int, limits: DataObjectCap) -> List[str]:
    if limits.max_data_nodes and count > limits.max_data_nodes:
        return [f"{count} nodos superan el maxDataNodes del servidor ({limits.max_data_nodes}). "
                "Divide la carga en varios envíos."]
    return []


@dataclass
class LogForm:
    uid: str
    name: str
    curves: List[o.Curve]
    rows: List[List[str]] = field(default_factory=list)
    time_index: bool = False

    def errors(self, limits: DataObjectCap) -> List[str]:
        errors = _uid_errors(self.uid, self.name)
        mnemonics = [c.mnemonic.strip() for c in self.curves]
        if not mnemonics:
            errors.append("Define al menos la curva índice.")
        if any(not m or "," in m for m in mnemonics):
            errors.append("Los mnemónicos no pueden estar vacíos ni contener comas.")
        if len(set(mnemonics)) != len(mnemonics):
            errors.append("Hay mnemónicos repetidos.")
        for i, c in enumerate(self.curves):
            if c.type_log_data not in o.LOG_DATA_TYPES:
                errors.append(f"Curva {c.mnemonic}: tipo de dato «{c.type_log_data}» no válido en WITSML.")
            if i == 0 and not self.time_index:
                if not c.unit:
                    errors.append(f"Curva índice {c.mnemonic}: la unidad de longitud es obligatoria (m o ft).")
                else:
                    errors += _length_error(f"Curva índice {c.mnemonic}", c.unit)
                if c.type_log_data not in _NUMERIC_TYPES | {_INDEX_ANY}:
                    errors.append(f"Curva índice {c.mnemonic}: en un log de profundidad debe ser numérica.")
            elif i == 0 and c.type_log_data not in ("date time", _INDEX_ANY):
                errors.append(f"Curva índice {c.mnemonic}: en un log de tiempo su tipo debe ser «date time».")
        width = len(self.curves)
        previous: Optional[object] = None
        for i, row in enumerate(self.rows, start=1):
            if len(row) != width:
                errors.append(f"Fila {i}: tiene {len(row)} valores y hay {width} curvas.")
                continue
            index = row[0]
            if self.time_index:
                if not _is_time(index):
                    errors.append(f"Fila {i}: «{index}» no es una fecha ISO 8601 (p. ej. 2026-12-01T08:00:00Z).")
                    continue
                key: object = datetime.fromisoformat(index.replace("Z", "+00:00"))
            else:
                if not _is_number(index):
                    errors.append(f"Fila {i}: el índice «{index}» no es numérico.")
                    continue
                key = float(index)
            if previous is not None and key <= previous:  # type: ignore[operator]
                errors.append(f"Fila {i}: el índice debe ser estrictamente creciente.")
            previous = key
        errors += _nodes_error(len(self.rows), limits)
        points = len(self.rows) * width
        if limits.max_data_points and points > limits.max_data_points:
            errors.append(f"{points} puntos superan el maxDataPoints del servidor ({limits.max_data_points}).")
        return errors

    def warnings(self) -> List[str]:
        """
        Avisos que no bloquean el envío. Store API §8.2: el diccionario de unidades
        es obligatorio en los atributos uom, pero para la unidad de una curva de
        datos solo se recomienda; el DataStore la acepta tal cual.
        """
        out = []
        for c in self.curves[1:]:
            if c.unit and not units.is_valid(c.unit):
                state = "está deprecada" if units.is_deprecated(c.unit) else "no está en el diccionario WITSML"
                out.append(f"Curva {c.mnemonic}: la unidad «{c.unit}» {state}. "
                           "Se enviará tal cual; otros sistemas podrían no reconocerla.")
        return out

    def to_xml(self, well_uid: str, wellbore_uid: str, *, name_well: str = "",
               name_wellbore: str = "") -> str:
        index = self.curves[0]
        return o.log_xml(well_uid, wellbore_uid, self.uid, self.name, (index.mnemonic, index.unit),
                         self.curves, self.rows,
                         index_type=o.TIME_INDEX if self.time_index else o.DEPTH_INDEX,
                         name_well=name_well, name_wellbore=name_wellbore)


@dataclass
class StationRow:
    uid: str
    md: str
    tvd: str = ""
    incl: str = ""
    azi: str = ""
    type_traj_station: str = "unknown"
    ns: str = ""
    ew: str = ""
    vsec: str = ""
    dls: str = ""


def _range_error(label: str, value: str, low: float, high: float, row: int) -> List[str]:
    if not value:
        return []
    if not _is_number(value) or not low <= float(value) <= high:
        return [f"Estación {row}: {label} debe estar entre {low:g} y {high:g}."]
    return []


@dataclass
class TrajectoryForm:
    uid: str
    name: str
    rows: List[StationRow] = field(default_factory=list)
    md_uom: str = "m"
    # UIDs ya presentes en el servidor: al agregar, un UID repetido reemplazaría esa estación.
    existing_uids: frozenset = frozenset()
    azi_vert_sect: str = ""  # dirección de la sección vertical en grados (plan u objetivo); vacía: no se envía

    def stations(self) -> List[o.TrajectoryStation]:
        num = lambda v: float(v) if v else None  # noqa: E731
        uids = _uid_generator("S", self.rows, self.existing_uids)
        return [o.TrajectoryStation(uid, float(r.md), self.md_uom, tvd=num(r.tvd), incl=num(r.incl),
                                    azi=num(r.azi), type_traj_station=r.type_traj_station or "unknown",
                                    disp_ns=num(r.ns), disp_ew=num(r.ew), vert_sect=num(r.vsec), dls=num(r.dls),
                                    dls_uom=survey.dls_uom(self.md_uom))
                for uid, r in zip(uids, self.rows)]

    def errors(self, limits: DataObjectCap) -> List[str]:
        errors = _uid_errors(self.uid, self.name)
        seen = set()
        for i, r in enumerate(self.rows, start=1):
            if r.uid in self.existing_uids:
                errors.append(f"Estación {i}: el UID «{r.uid}» ya existe en la trayectoria; "
                              "usa otro o déjalo vacío.")
            elif r.uid and r.uid in seen:
                errors.append(f"Estación {i}: UID «{r.uid}» repetido.")
            seen.add(r.uid)
            if not _is_number(r.md):
                errors.append(f"Estación {i}: MD es obligatoria y numérica.")
            for label, value in (("TVD", r.tvd), ("N/S", r.ns), ("E/W", r.ew), ("Sección vertical", r.vsec),
                                 ("DLS", r.dls)):
                if value and not _is_number(value):
                    errors.append(f"Estación {i}: {label} debe ser numérica.")
            errors += _range_error("la inclinación", r.incl, 0, 180, i)
            errors += _range_error("el azimut", r.azi, 0, 360, i)
            if (r.type_traj_station or "unknown") not in units.TRAJ_STATION_TYPES:
                errors.append(f"Estación {i}: tipo de estación «{r.type_traj_station}» no válido en WITSML.")
        errors += _length_error("Unidad de profundidad", self.md_uom)
        if self.azi_vert_sect and (not _is_number(self.azi_vert_sect)
                                   or not 0 <= float(self.azi_vert_sect) <= 360):
            errors.append("La dirección de la sección vertical debe ser un azimut entre 0 y 360°.")
        return errors + _nodes_error(len(self.rows), limits)

    def to_xml(self, well_uid: str, wellbore_uid: str, *, name_well: str = "",
               name_wellbore: str = "") -> str:
        azi = float(self.azi_vert_sect) if _is_number(self.azi_vert_sect) else None
        return o.trajectory_xml(well_uid, wellbore_uid, self.uid, self.name, self.stations(),
                                name_well=name_well, name_wellbore=name_wellbore, azi_vert_sect=azi)


@dataclass
class IntervalRow:
    uid: str
    top: str
    bottom: str
    source: str = "interpreted"  # typeLithology (LithologySource)


@dataclass
class MudLogForm:
    uid: str
    name: str
    rows: List[IntervalRow] = field(default_factory=list)
    md_uom: str = "m"
    existing_uids: frozenset = frozenset()

    def intervals(self) -> List[o.GeologyInterval]:
        uids = _uid_generator("G", self.rows, self.existing_uids)
        return [o.GeologyInterval(uid, float(r.top), float(r.bottom), self.md_uom, r.source or "interpreted")
                for uid, r in zip(uids, self.rows)]

    def errors(self, limits: DataObjectCap) -> List[str]:
        errors = _uid_errors(self.uid, self.name)
        seen = set()
        for i, r in enumerate(self.rows, start=1):
            if r.uid in self.existing_uids:
                errors.append(f"Intervalo {i}: el UID «{r.uid}» ya existe en el mudLog; "
                              "usa otro o déjalo vacío.")
            elif r.uid and r.uid in seen:
                errors.append(f"Intervalo {i}: UID «{r.uid}» repetido.")
            seen.add(r.uid)
            if not (_is_number(r.top) and _is_number(r.bottom)):
                errors.append(f"Intervalo {i}: tope y base son obligatorios y numéricos.")
            elif float(r.top) > float(r.bottom):
                # Tope igual a la base es válido: intervalo puntual (decisión del 14-dic-2026).
                errors.append(f"Intervalo {i}: el tope no puede ser mayor que la base.")
            if (r.source or "interpreted") not in units.LITHOLOGY_SOURCES:
                errors.append(f"Intervalo {i}: fuente de litología «{r.source}» no válida "
                              f"({', '.join(units.LITHOLOGY_SOURCES)}).")
        errors += _length_error("Unidad de profundidad", self.md_uom)
        return errors + _nodes_error(len(self.rows), limits)

    def to_xml(self, well_uid: str, wellbore_uid: str, *, name_well: str = "",
               name_wellbore: str = "") -> str:
        return o.mudlog_xml(well_uid, wellbore_uid, self.uid, self.name, self.intervals(),
                            name_well=name_well, name_wellbore=name_wellbore)


def _uid_generator(prefix: str, rows, existing: frozenset):
    """UIDs para filas sin UID: prefijo + número, saltando los existentes y los ya usados."""
    taken = set(existing) | {r.uid for r in rows if r.uid}
    # Se continúa después del número más alto existente (S9 → S10) para que el orden de UIDs siga al de MD.
    numbers = [int(u[len(prefix):]) for u in existing if u.startswith(prefix) and u[len(prefix):].isdigit()]
    n = max(numbers, default=0)
    for r in rows:
        if r.uid:
            yield r.uid
            continue
        n += 1
        while f"{prefix}{n}" in taken:
            n += 1
        taken.add(f"{prefix}{n}")
        yield f"{prefix}{n}"


def curves_from(rows: Sequence[Sequence[str]]) -> List[o.Curve]:
    """Curvas desde filas (mnemónico, unidad, tipo)."""
    return [o.Curve(r[0].strip(), (r[1] if len(r) > 1 else "").strip(),
                    (r[2] if len(r) > 2 and r[2].strip() else "double").strip()) for r in rows]
