"""
Archivos de perfiles de mapeo: JSON v4, archivos del cliente anterior (JSON «2.0» y CSV)
y su base SQLite `sentinel_store.db`, que se abre solo para lectura.
"""
import csv
import io
import json
import sqlite3
from pathlib import Path
from typing import Dict, List, Sequence

from features.channel_mapping.domain.mapping import MappingProfile
from features.channel_mapping.domain.profile_io import (
    ImportResult, ProfileFormatError, export_profiles, import_v4, legacy_profile,
)
from features.wits0_ingestion.domain.sources import SourceConfig, TransportKind

_LEGACY_KINDS = {"TCP/IP Cliente": TransportKind.TCP_CLIENT, "TCP/IP Servidor": TransportKind.TCP_SERVER,
                 "UDP Datagrama": TransportKind.UDP, "Serial RS-232": TransportKind.SERIAL}


class ProfileFileError(ValueError):
    """No se pudo leer el archivo como perfiles; el mensaje se muestra al usuario."""


def write_profiles(path, profiles: Sequence[MappingProfile]) -> None:
    Path(path).write_text(json.dumps(export_profiles(profiles), indent=2, ensure_ascii=False), encoding="utf-8")


def _legacy_rows_json(data) -> List[Dict]:
    rows = data.get("channels", []) if isinstance(data, dict) else data
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        raise ProfileFileError("El JSON no tiene la estructura de canales del cliente anterior.")
    return rows


def _read_json(path: Path) -> ImportResult:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise ProfileFileError(f"El archivo no es un JSON válido: {exc}") from exc
    if isinstance(data, dict) and "format" in data:
        try:
            return import_v4(data)
        except ProfileFormatError as exc:
            raise ProfileFileError(str(exc)) from exc
    if isinstance(data, dict) and "channels" not in data:
        raise ProfileFileError("El JSON no es de perfiles de mapeo (ni v4 ni del cliente anterior).")
    rows = _legacy_rows_json(data)
    name = (data.get("tab_name") if isinstance(data, dict) else "") or path.stem
    profile, notes = legacy_profile(str(name).strip(), rows)
    return ImportResult([profile], [], notes)


def _read_csv(path: Path) -> ImportResult:
    text = path.read_text(encoding="utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    fields = [f.strip().lower() for f in reader.fieldnames or []]
    if "channel" not in fields or "mnemonic" not in fields:
        raise ProfileFileError("El CSV no tiene las columnas channel y mnemonic del cliente anterior.")
    rows = [{k.strip().lower(): v for k, v in r.items() if k} for r in reader]
    profile, notes = legacy_profile(path.stem, rows)
    return ImportResult([profile], [], notes)


def _read_database(path: Path) -> ImportResult:
    try:
        con = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    except sqlite3.Error as exc:
        raise ProfileFileError(f"No se pudo abrir la base de datos: {exc}") from exc
    con.row_factory = sqlite3.Row
    try:
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"wits0_connections", "channel_mappings"} <= tables:
            raise ProfileFileError("La base de datos no es la del cliente anterior (sentinel_store.db).")
        tab_order = {}
        if "connection_tabs" in tables:
            for r in con.execute("SELECT connection_id, tab_name, tab_order FROM connection_tabs"):
                tab_order[(r["connection_id"], r["tab_name"])] = r["tab_order"] or 0
        result = ImportResult()
        for conn in con.execute("SELECT * FROM wits0_connections ORDER BY id"):
            mappings = con.execute("SELECT * FROM channel_mappings WHERE connection_id = ? ORDER BY id",
                                   (conn["id"],)).fetchall()
            tabs: Dict[str, List[Dict]] = {}
            for m in mappings:
                role = "depth" if m["depth_index"] == "Present" else (
                    "time" if m["time_index"] in ("Present", "Date Time") else "")
                tabs.setdefault(m["tab_name"] or "General", []).append({
                    "channel": m["raw_mnemonic"], "source_channel": m["source_raw_mnemonic"],
                    "mnemonic": m["witsml_channel"], "uom": m["uom"], "description": m["description"],
                    "index_role": role, "offset": m["offset"], "enabled": m["enabled"]})
            names = []
            for tab in sorted(tabs, key=lambda t: tab_order.get((conn["id"], t), 0)):
                profile, notes = legacy_profile(f"{conn['name']} · {tab}", tabs[tab])
                result.profiles.append(profile)
                result.notes += notes
                names.append(profile.name)
            kind = _LEGACY_KINDS.get(conn["type"], TransportKind.TCP_CLIENT)
            result.sources.append(SourceConfig(
                conn["name"], kind, host=conn["host"] or "127.0.0.1", port=int(conn["port"] or 1153),
                bind_host=conn["bind_host"] or "0.0.0.0", serial_port=conn["serial_port"] or "",
                baudrate=int(conn["baudrate"] or 9600), parity=conn["parity"] or "N",
                bytesize=int(conn["bytesize"] or 8), stopbits=int(conn["stopbits"] or 1),
                profile_name=names[0] if names else ""))
            if len(names) > 1:
                result.notes.append(f"La conexión «{conn['name']}» tenía {len(names)} pestañas: la fuente usa "
                                    f"«{names[0]}»; los demás perfiles quedan disponibles.")
        if result.sources:
            result.notes.append("Las fuentes se importan sin destinos (solo monitoreo): agrega los destinos y sus "
                                "contraseñas en «Fuentes WITS0».")
        return result
    except sqlite3.Error as exc:
        raise ProfileFileError(f"No se pudo leer la base de datos: {exc}") from exc
    finally:
        con.close()


def read_profiles(path) -> ImportResult:
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".json":
        return _read_json(path)
    if suffix == ".csv":
        return _read_csv(path)
    if suffix in (".db", ".sqlite", ".sqlite3"):
        return _read_database(path)
    raise ProfileFileError("Usa un archivo de perfiles .json, un .csv del cliente anterior o su base "
                           "sentinel_store.db.")
