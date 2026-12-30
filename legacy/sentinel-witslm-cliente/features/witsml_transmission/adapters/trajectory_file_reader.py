"""
features/witsml_transmission/adapters/trajectory_file_reader.py
Lector local de trayectorias WITSML desde XLSX/XLSM o XML.

No requiere openpyxl ni pandas: usa zipfile + XML estándar para leer el libro
de Excel y normaliza las estaciones a unidades métricas WITSML.
"""
from __future__ import annotations

import posixpath
import re
import unicodedata
import zipfile
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple
from xml.etree import ElementTree as StdET

try:
    from defusedxml import ElementTree as SafeET
except (ImportError, ModuleNotFoundError):
    SafeET = StdET

from features.witsml_transmission.domain.models import (
    TrajectoryDataBatch, TrajectoryImportResult, TrajectoryStation
)
from features.witsml_transmission.domain.trajectory_validation import (
    minimum_curvature_delta,
    normalize_angle_to_degrees,
    normalize_dls_to_metric,
    normalize_length_to_meters,
    validate_stations,
)
from features.witsml_transmission.ports.trajectory_reader import TrajectoryReaderPort


_XLSX_MAIN_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_REL_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_CELL_REF_RE = re.compile(r"^([A-Za-z]+)(\d+)$")

_HEADER_ALIASES: Dict[str, Tuple[str, ...]] = {
    "md": (
        "md", "measured depth", "measured depth md", "profundidad medida",
        "profundidad medida md", "depth", "prof",
    ),
    "tvd": (
        "tvd", "true vertical depth", "profundidad vertical verdadera",
        "profundidad vertical", "tvd true vertical depth",
    ),
    "inc": (
        "inc", "incl", "inclination", "inclinacion", "inclinación",
        "angle of inclination", "angulo de inclinacion", "ángulo de inclinación",
    ),
    "azi": (
        "azi", "azimuth", "azimut", "azimutal", "azimuth angle",
        "angulo de azimut", "ángulo de azimut",
    ),
    "ns": (
        "n/s", "ns", "north", "south", "northing", "north south",
        "norte/sur", "norte sur", "dispns", "disp ns", "desplazamiento ns",
    ),
    "ew": (
        "e/w", "ew", "east", "west", "easting", "east west",
        "este/oeste", "este oeste", "dispew", "disp ew", "desplazamiento ew",
    ),
    "vsec": (
        "vsec", "v sec", "vertical section", "vert sect", "vert section",
        "seccion vertical", "sección vertical", "seccion vert", "sección vert",
    ),
    "dls": (
        "dls", "dleg", "dogleg", "dogleg severity", "dog leg severity",
        "severidad de dogleg", "severidad dogleg", "dls deg/30", "dls dega/30",
    ),
}


class TrajectoryFileReader(TrajectoryReaderPort):
    """Implementación estándar del puerto de lectura de trayectorias."""

    def read(self, file_path: str) -> Tuple[bool, str, Optional[TrajectoryImportResult]]:
        path = Path(file_path)
        if not path.exists() or not path.is_file():
            return False, f"El archivo no existe o no es accesible: {file_path}", None

        suffix = path.suffix.lower()
        try:
            if suffix in (".xlsx", ".xlsm"):
                return self._read_xlsx(path)
            if suffix == ".xml":
                return self._read_xml(path)
            return (
                False,
                "Formato no soportado. Use una planilla XLSX/XLSM o un XML WITSML.",
                None,
            )
        except Exception as exc:
            return False, f"No se pudo interpretar la trayectoria: {exc}", None

    # -------------------------------------------------------------------------
    # Excel (XLSX/XLSM) sin dependencias externas
    # -------------------------------------------------------------------------
    def _read_xlsx(self, path: Path) -> Tuple[bool, str, Optional[TrajectoryImportResult]]:
        sheets = self._read_xlsx_sheets(path)
        if not sheets:
            return False, "El archivo XLSX no contiene hojas legibles.", None

        warnings: List[str] = []
        selected_sheet = ""
        header_index = -1
        header_map: Dict[str, Tuple[int, str]] = {}
        rows: List[List[Any]] = []

        for sheet_name, sheet_rows in sheets:
            detected = self._detect_header(sheet_rows)
            if detected is not None:
                selected_sheet = sheet_name
                header_index, header_map = detected
                rows = sheet_rows
                break

        if header_index < 0:
            return (
                False,
                "No se encontró una cabecera con columnas de MD, inclinación y azimut "
                "en ninguna hoja del libro.",
                None,
            )

        if "tvd" not in header_map:
            warnings.append(
                "La planilla no contiene columna TVD; se calculará por curvatura mínima."
            )
        if "dls" not in header_map:
            warnings.append(
                "La planilla no contiene columna DLS; se calculará por curvatura mínima."
            )

        stations: List[TrajectoryStation] = []
        source_length_units = set()
        source_angle_units = set()
        source_dls_units = set()

        for row_index in range(header_index + 1, len(rows)):
            row = rows[row_index]
            md_raw = self._cell(row, header_map, "md")
            if md_raw is None or str(md_raw).strip() == "":
                continue

            try:
                md_source = float(md_raw)
            except (TypeError, ValueError):
                warnings.append(
                    f"Fila {row_index + 1}: MD no numérico; la fila se omitió."
                )
                continue

            inc_raw = self._cell(row, header_map, "inc")
            azi_raw = self._cell(row, header_map, "azi")
            if inc_raw is None or azi_raw is None:
                warnings.append(
                    f"Fila {row_index + 1}: falta inclinación o azimut; la fila se omitió."
                )
                continue

            try:
                inc_source = float(inc_raw)
                azi_source = float(azi_raw)
            except (TypeError, ValueError):
                warnings.append(
                    f"Fila {row_index + 1}: inclinación o azimut no numérico; "
                    "la fila se omitió."
                )
                continue

            md_unit = self._length_unit(header_map, "md", "m")
            tvd_unit = self._length_unit(header_map, "tvd", md_unit)
            ns_unit = self._length_unit(header_map, "ns", md_unit)
            ew_unit = self._length_unit(header_map, "ew", md_unit)
            vsec_unit = self._length_unit(header_map, "vsec", md_unit)
            inc_unit = self._angle_unit(header_map, "inc")
            azi_unit = self._angle_unit(header_map, "azi")
            dls_unit = self._dls_unit(header_map, "dls")

            source_length_units.update((md_unit, tvd_unit, ns_unit, ew_unit, vsec_unit))
            source_angle_units.update((inc_unit, azi_unit))
            source_dls_units.add(dls_unit)

            md = normalize_length_to_meters(md_source, md_unit)
            inc = normalize_angle_to_degrees(inc_source, inc_unit)
            azi = normalize_angle_to_degrees(azi_source, azi_unit) % 360.0
            tvd_source = self._optional_float(self._cell(row, header_map, "tvd"))
            ns_source = self._optional_float(self._cell(row, header_map, "ns"))
            ew_source = self._optional_float(self._cell(row, header_map, "ew"))
            vsec_source = self._optional_float(self._cell(row, header_map, "vsec"))
            dls_source = self._optional_float(self._cell(row, header_map, "dls"))

            tvd = (
                normalize_length_to_meters(tvd_source, tvd_unit)
                if tvd_source is not None else None
            )
            disp_ns = (
                normalize_length_to_meters(ns_source, ns_unit)
                if ns_source is not None else None
            )
            disp_ew = (
                normalize_length_to_meters(ew_source, ew_unit)
                if ew_source is not None else None
            )
            vert_sect = (
                normalize_length_to_meters(vsec_source, vsec_unit)
                if vsec_source is not None else None
            )
            dls = (
                normalize_dls_to_metric(dls_source, dls_unit)
                if dls_source is not None else None
            )

            if not stations:
                if tvd is None:
                    warnings.append(
                        "La primera estación no contiene TVD; se asumió 0.0 m."
                    )
                tvd = 0.0 if tvd is None else tvd
                disp_ns = 0.0 if disp_ns is None else disp_ns
                disp_ew = 0.0 if disp_ew is None else disp_ew
                vert_sect = 0.0 if vert_sect is None else vert_sect
                dls = 0.0 if dls is None else dls
            else:
                previous = stations[-1]
                delta_tvd, delta_ns, delta_ew, delta_dls = minimum_curvature_delta(
                    previous.md, previous.incl, previous.azi, md, inc, azi
                )
                tvd = previous.tvd + delta_tvd if tvd is None else tvd
                disp_ns = previous.disp_ns + delta_ns if disp_ns is None else disp_ns
                disp_ew = previous.disp_ew + delta_ew if disp_ew is None else disp_ew
                vert_sect = 0.0 if vert_sect is None else vert_sect
                dls = delta_dls if dls is None else dls

            stations.append(
                TrajectoryStation(
                    uid=f"trajStn-{len(stations) + 1}",
                    md=md,
                    tvd=float(tvd),
                    incl=inc,
                    azi=azi,
                    disp_ns=float(disp_ns),
                    disp_ew=float(disp_ew),
                    vert_sect=float(vert_sect),
                    dls=float(dls),
                    type_traj_station="unknown",
                    md_uom="m",
                    angle_uom="dega",
                    dls_uom="dega/30m",
                )
            )

        if not stations:
            return (
                False,
                f"La hoja '{selected_sheet}' no contiene filas de estaciones válidas.",
                None,
            )

        valid, errors = validate_stations(stations)
        if not valid:
            return False, "La trayectoria contiene errores:\n" + "\n".join(errors), None

        base_name = path.stem
        source_units = self._describe_source_units(
            source_length_units, source_angle_units, source_dls_units
        )
        batch = TrajectoryDataBatch(
            uid_well=base_name,
            name_well=base_name,
            uid_wellbore=base_name,
            name_wellbore=base_name,
            uid_trajectory=base_name,
            name_trajectory=base_name,
            stations=stations,
            schema_version="1.4.1.1",
        )
        result = TrajectoryImportResult(
            batch=batch,
            source_path=str(path),
            source_format=f"XLSX · hoja '{selected_sheet}'",
            source_units=source_units,
            warnings=tuple(warnings),
        )
        return True, self._success_message(result), result

    @staticmethod
    def _read_xlsx_sheets(path: Path) -> List[Tuple[str, List[List[Any]]]]:
        with zipfile.ZipFile(path) as archive:
            shared_strings = TrajectoryFileReader._read_shared_strings(archive)
            workbook = SafeET.fromstring(archive.read("xl/workbook.xml"))
            rels = TrajectoryFileReader._read_workbook_rels(archive)

            sheets: List[Tuple[str, List[List[Any]]]] = []
            for sheet in workbook.iter(f"{_XLSX_MAIN_NS}sheet"):
                name = sheet.attrib.get("name", "Hoja")
                rel_id = sheet.attrib.get(f"{_REL_NS}id", "")
                target = rels.get(rel_id, "")
                if not target:
                    continue
                sheet_path = TrajectoryFileReader._resolve_sheet_path(target)
                try:
                    root = SafeET.fromstring(archive.read(sheet_path))
                except KeyError:
                    continue
                sheets.append(
                    (name, TrajectoryFileReader._read_sheet_rows(root, shared_strings))
                )
            return sheets

    @staticmethod
    def _read_shared_strings(archive: zipfile.ZipFile) -> List[str]:
        try:
            root = SafeET.fromstring(archive.read("xl/sharedStrings.xml"))
        except KeyError:
            return []
        strings: List[str] = []
        for item in root.iter(f"{_XLSX_MAIN_NS}si"):
            strings.append(
                "".join(
                    node.text or "" for node in item.iter(f"{_XLSX_MAIN_NS}t")
                )
            )
        return strings

    @staticmethod
    def _read_workbook_rels(archive: zipfile.ZipFile) -> Dict[str, str]:
        try:
            root = SafeET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        except KeyError:
            return {}
        rels: Dict[str, str] = {}
        for rel in root:
            rel_id = rel.attrib.get("Id", "")
            target = rel.attrib.get("Target", "")
            if rel_id and target:
                rels[rel_id] = target
        return rels

    @staticmethod
    def _resolve_sheet_path(target: str) -> str:
        clean = str(target).replace("\\", "/").lstrip("/")
        if clean.startswith("xl/"):
            return clean
        return posixpath.normpath(posixpath.join("xl", clean))

    @staticmethod
    def _read_sheet_rows(
        root: StdET.Element,
        shared_strings: Sequence[str],
    ) -> List[List[Any]]:
        rows: List[List[Any]] = []
        for row_element in root.iter(f"{_XLSX_MAIN_NS}row"):
            cells: Dict[int, Any] = {}
            max_column = 0
            for cell in row_element.findall(f"{_XLSX_MAIN_NS}c"):
                reference = cell.attrib.get("r", "")
                column = TrajectoryFileReader._column_index(reference)
                if column <= 0:
                    continue
                value = TrajectoryFileReader._cell_value(cell, shared_strings)
                cells[column] = value
                max_column = max(max_column, column)
            if max_column <= 0:
                continue
            row_values = [cells.get(index) for index in range(1, max_column + 1)]
            if any(value not in (None, "") for value in row_values):
                rows.append(row_values)
        return rows

    @staticmethod
    def _cell_value(cell: StdET.Element, shared_strings: Sequence[str]) -> Any:
        cell_type = cell.attrib.get("t", "")
        if cell_type == "inlineStr":
            return "".join(
                node.text or "" for node in cell.iter(f"{_XLSX_MAIN_NS}t")
            )
        value_node = cell.find(f"{_XLSX_MAIN_NS}v")
        raw = value_node.text if value_node is not None else None
        if raw is None:
            return None
        if cell_type == "s":
            try:
                return shared_strings[int(raw)]
            except (ValueError, IndexError):
                return None
        if cell_type == "b":
            return str(raw).strip() == "1"
        if cell_type in ("str", "e"):
            return raw
        try:
            return float(raw)
        except (TypeError, ValueError):
            return raw

    @staticmethod
    def _column_index(reference: str) -> int:
        match = _CELL_REF_RE.match(str(reference or "").strip())
        if not match:
            return 0
        letters = match.group(1).upper()
        index = 0
        for char in letters:
            index = index * 26 + (ord(char) - ord("A") + 1)
        return index

    @staticmethod
    def _detect_header(
        rows: Sequence[Sequence[Any]],
    ) -> Optional[Tuple[int, Dict[str, Tuple[int, str]]]]:
        for row_index, row in enumerate(rows[:100]):
            mapping: Dict[str, Tuple[int, str]] = {}
            for column, raw in enumerate(row):
                if raw is None or str(raw).strip() == "":
                    continue
                key, unit = TrajectoryFileReader._classify_header(str(raw))
                if key and key not in mapping:
                    mapping[key] = (column, unit)
            if "md" in mapping and "inc" in mapping and "azi" in mapping:
                return row_index, mapping
        return None

    @staticmethod
    def _classify_header(raw: str) -> Tuple[str, str]:
        normalized = TrajectoryFileReader._normalize_header(raw)
        unit_match = re.search(r"[\(\[]([^\)\]]*)[\)\]]", normalized)
        unit_text = unit_match.group(1).strip() if unit_match else ""
        base = re.sub(r"[\(\[]([^\)\]]*)[\)\]]", "", normalized).strip()
        base = re.sub(r"\s+", " ", base)

        for key, aliases in _HEADER_ALIASES.items():
            if base in aliases:
                return key, unit_text
        return "", unit_text

    @staticmethod
    def _normalize_header(raw: str) -> str:
        text = unicodedata.normalize("NFKD", str(raw or ""))
        text = "".join(char for char in text if not unicodedata.combining(char))
        text = text.lower().replace("°", " deg ")
        text = text.replace("_", " ").replace("-", " ")
        return re.sub(r"\s+", " ", text).strip()

    @staticmethod
    def _cell(
        row: Sequence[Any],
        header_map: Dict[str, Tuple[int, str]],
        key: str,
    ) -> Any:
        entry = header_map.get(key)
        if entry is None:
            return None
        column = entry[0]
        return row[column] if column < len(row) else None

    @staticmethod
    def _optional_float(value: Any) -> Optional[float]:
        if value is None or str(value).strip() == "":
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _length_unit(
        header_map: Dict[str, Tuple[int, str]],
        key: str,
        default: str,
    ) -> str:
        entry = header_map.get(key)
        unit = entry[1].strip().lower() if entry else ""
        if unit in ("ft", "pie", "pies", "foot", "feet"):
            return "ft"
        if unit in ("m", "metro", "metros", "meter", "meters"):
            return "m"
        return default or "m"

    @staticmethod
    def _angle_unit(header_map: Dict[str, Tuple[int, str]], key: str) -> str:
        entry = header_map.get(key)
        unit = entry[1].strip().lower() if entry else ""
        if "rad" in unit:
            return "rad"
        return "dega"

    @staticmethod
    def _dls_unit(header_map: Dict[str, Tuple[int, str]], key: str) -> str:
        entry = header_map.get(key)
        unit = entry[1].strip().lower().replace(" ", "") if entry else ""
        if "100" in unit and "ft" in unit:
            return "dega/100ft"
        if "100" in unit and "m" in unit:
            return "dega/100m"
        if "ft" in unit:
            return "dega/30ft"
        return "dega/30m"

    @staticmethod
    def _describe_source_units(
        length_units: Iterable[str],
        angle_units: Iterable[str],
        dls_units: Iterable[str],
    ) -> str:
        lengths = sorted({unit for unit in length_units if unit})
        angles = sorted({unit for unit in angle_units if unit})
        dls = sorted({unit for unit in dls_units if unit})
        parts = []
        if lengths:
            parts.append("longitudes: " + ", ".join(lengths))
        if angles:
            parts.append("ángulos: " + ", ".join(angles))
        if dls:
            parts.append("DLS: " + ", ".join(dls))
        return "; ".join(parts)

    # -------------------------------------------------------------------------
    # XML WITSML
    # -------------------------------------------------------------------------
    def _read_xml(self, path: Path) -> Tuple[bool, str, Optional[TrajectoryImportResult]]:
        return self.parse_xml(path.read_bytes(), str(path))

    def parse_xml(
        self,
        data: bytes,
        source_path: str = "<servidor>",
    ) -> Tuple[bool, str, Optional[TrajectoryImportResult]]:
        """Interpreta un XML WITSML sin propagar errores al llamador."""
        try:
            return self._parse_xml(data, source_path)
        except Exception as exc:
            return (
                False,
                f"No se pudo interpretar el XML de trayectoria: {exc}",
                None,
            )

    def _parse_xml(
        self,
        data: bytes,
        source_path: str = "<servidor>",
    ) -> Tuple[bool, str, Optional[TrajectoryImportResult]]:
        """Interpreta un XML WITSML ya descargado o leído desde disco."""
        root = SafeET.fromstring(data)
        trajectories = [
            element for element in root.iter()
            if self._local_name(element.tag) == "trajectory"
        ]
        if not trajectories:
            return False, "El XML no contiene un objeto <trajectory>.", None

        warnings: List[str] = []
        if len(trajectories) > 1:
            warnings.append(
                f"El XML contiene {len(trajectories)} trayectorias; se cargó la primera."
            )
        trajectory = trajectories[0]
        schema_version = (
            root.attrib.get("version")
            or trajectory.attrib.get("version")
            or "1.4.1.1"
        )

        uid_well = str(trajectory.attrib.get("uidWell", "")).strip()
        uid_wellbore = str(trajectory.attrib.get("uidWellbore", "")).strip()
        uid_trajectory = str(trajectory.attrib.get("uid", "")).strip()
        name_well = self._child_text(trajectory, "nameWell") or uid_well
        name_wellbore = self._child_text(trajectory, "nameWellbore") or uid_wellbore
        name_trajectory = self._child_text(trajectory, "name") or uid_trajectory

        stations: List[TrajectoryStation] = []
        source_length_units = set()
        source_angle_units = set()
        source_dls_units = set()

        for station_element in trajectory:
            if self._local_name(station_element.tag) != "trajectorystation":
                continue
            uid = str(station_element.attrib.get("uid", "")).strip()
            md = self._child_float(station_element, "md")
            inc = self._child_float(station_element, "incl")
            azi = self._child_float(station_element, "azi")
            if md is None or inc is None or azi is None:
                warnings.append(
                    f"Estación '{uid or len(stations) + 1}' sin md/incl/azi; se omitió."
                )
                continue

            md_unit = self._child_uom(station_element, "md", "m")
            tvd_unit = self._child_uom(station_element, "tvd", md_unit)
            ns_unit = self._child_uom(station_element, "dispNs", md_unit)
            ew_unit = self._child_uom(station_element, "dispEw", md_unit)
            vsec_unit = self._child_uom(station_element, "vertSect", md_unit)
            inc_unit = self._child_uom(station_element, "incl", "dega")
            azi_unit = self._child_uom(station_element, "azi", "dega")
            dls_unit = self._child_uom(station_element, "dls", "dega/30m")

            source_length_units.update((md_unit, tvd_unit, ns_unit, ew_unit, vsec_unit))
            source_angle_units.update((inc_unit, azi_unit))
            source_dls_units.add(dls_unit)

            md_m = normalize_length_to_meters(md, md_unit)
            inc_deg = normalize_angle_to_degrees(inc, inc_unit)
            azi_deg = normalize_angle_to_degrees(azi, azi_unit) % 360.0
            tvd_raw = self._child_float(station_element, "tvd")
            ns_raw = self._child_float(station_element, "dispNs")
            ew_raw = self._child_float(station_element, "dispEw")
            vsec_raw = self._child_float(station_element, "vertSect")
            dls_raw = self._child_float(station_element, "dls")

            tvd = (
                normalize_length_to_meters(tvd_raw, tvd_unit)
                if tvd_raw is not None else None
            )
            disp_ns = (
                normalize_length_to_meters(ns_raw, ns_unit)
                if ns_raw is not None else None
            )
            disp_ew = (
                normalize_length_to_meters(ew_raw, ew_unit)
                if ew_raw is not None else None
            )
            vert_sect = (
                normalize_length_to_meters(vsec_raw, vsec_unit)
                if vsec_raw is not None else None
            )
            dls = (
                normalize_dls_to_metric(dls_raw, dls_unit)
                if dls_raw is not None else None
            )

            if not stations:
                tvd = 0.0 if tvd is None else tvd
                disp_ns = 0.0 if disp_ns is None else disp_ns
                disp_ew = 0.0 if disp_ew is None else disp_ew
                vert_sect = 0.0 if vert_sect is None else vert_sect
                dls = 0.0 if dls is None else dls
            else:
                previous = stations[-1]
                delta_tvd, delta_ns, delta_ew, delta_dls = minimum_curvature_delta(
                    previous.md, previous.incl, previous.azi, md_m, inc_deg, azi_deg
                )
                tvd = previous.tvd + delta_tvd if tvd is None else tvd
                disp_ns = previous.disp_ns + delta_ns if disp_ns is None else disp_ns
                disp_ew = previous.disp_ew + delta_ew if disp_ew is None else disp_ew
                vert_sect = 0.0 if vert_sect is None else vert_sect
                dls = delta_dls if dls is None else dls

            stations.append(
                TrajectoryStation(
                    uid=uid or f"trajStn-{len(stations) + 1}",
                    md=md_m,
                    tvd=float(tvd),
                    incl=inc_deg,
                    azi=azi_deg,
                    disp_ns=float(disp_ns),
                    disp_ew=float(disp_ew),
                    vert_sect=float(vert_sect),
                    dls=float(dls),
                    type_traj_station=(
                        self._child_text(station_element, "typeTrajStation")
                        or "unknown"
                    ),
                    d_tim_stn=self._child_text(station_element, "dTimStn") or None,
                    md_uom="m",
                    angle_uom="dega",
                    dls_uom="dega/30m",
                )
            )

        if not stations:
            return False, "El XML no contiene estaciones de trayectoria válidas.", None

        valid, errors = validate_stations(stations)
        if not valid:
            return False, "La trayectoria contiene errores:\n" + "\n".join(errors), None

        base_name = Path(source_path).stem if source_path else "trajectory"
        if not base_name or base_name.startswith("<"):
            base_name = "trajectory"
        batch = TrajectoryDataBatch(
            uid_well=uid_well or base_name,
            name_well=name_well or uid_well or base_name,
            uid_wellbore=uid_wellbore or base_name,
            name_wellbore=name_wellbore or uid_wellbore or base_name,
            uid_trajectory=uid_trajectory or base_name,
            name_trajectory=name_trajectory or uid_trajectory or base_name,
            stations=stations,
            schema_version=str(schema_version),
        )
        result = TrajectoryImportResult(
            batch=batch,
            source_path=source_path,
            source_format=f"XML WITSML {schema_version}",
            source_units=self._describe_source_units(
                source_length_units, source_angle_units, source_dls_units
            ),
            warnings=tuple(warnings),
        )
        return True, self._success_message(result), result

    @staticmethod
    def _local_name(tag: Any) -> str:
        text = str(tag or "")
        return text.rsplit("}", 1)[-1].lower()

    @staticmethod
    def _child_text(element: StdET.Element, local_name: str) -> str:
        for child in element:
            if TrajectoryFileReader._local_name(child.tag) == local_name.lower():
                return str(child.text or "").strip()
        return ""

    @staticmethod
    def _child_float(element: StdET.Element, local_name: str) -> Optional[float]:
        text = TrajectoryFileReader._child_text(element, local_name)
        if not text:
            return None
        try:
            return float(text)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _child_uom(element: StdET.Element, local_name: str, default: str) -> str:
        for child in element:
            if TrajectoryFileReader._local_name(child.tag) == local_name.lower():
                return str(child.attrib.get("uom", default)).strip() or default
        return default

    @staticmethod
    def _success_message(result: TrajectoryImportResult) -> str:
        batch = result.batch
        return (
            f"Se importaron {len(batch.stations)} estaciones "
            f"({batch.md_mn:.2f}–{batch.md_mx:.2f} m)."
        )
