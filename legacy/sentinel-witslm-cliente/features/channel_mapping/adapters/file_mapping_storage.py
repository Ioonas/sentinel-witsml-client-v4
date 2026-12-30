import os
import csv
import json
import unicodedata
from typing import List, Dict, Any, Tuple, Optional
from features.channel_mapping.ports.mapping_file_storage import MappingFileStoragePort

def strip_accents(text: Optional[str]) -> str:
    if not text:
        return ""
    text_str = str(text).strip()
    normalized = unicodedata.normalize("NFD", text_str)
    return "".join(c for c in normalized if unicodedata.category(c) != "Mn")

def clean_technical_text(text: Optional[str], upper: bool = True) -> str:
    cleaned = strip_accents(text)
    return cleaned.upper() if upper else cleaned

def normalize_channel_code(code: Any) -> Optional[str]:
    if code is None:
        return None
    raw = str(code).replace(".", "").strip()
    if not raw or raw.lower() in ("null", "none"):
        return None
    digits = "".join(ch for ch in raw if ch.isdigit())
    return digits.zfill(4) if digits else None

def normalize_index_role(role_val: Any) -> str:
    if role_val is None:
        return "none"
    val = strip_accents(str(role_val)).strip().lower()
    if val in ("depth", "profundidad", "present_depth", "d"):
        return "depth"
    if val in ("time", "tiempo", "date time", "datetime", "t"):
        return "time"
    return "none"

class FileMappingStorageAdapter(MappingFileStoragePort):
    def export_mappings(self, file_path: str, tab_name: str, channels: List[Dict[str, Any]]) -> bool:
        ext = os.path.splitext(file_path)[1].lower()
        clean_channels = []
        for ch in channels:
            raw_code = normalize_channel_code(ch.get("channel") or ch.get("raw_mnemonic"))
            if not raw_code:
                continue
            raw_src = normalize_channel_code(ch.get("source_channel") or ch.get("source_raw_mnemonic"))
            source_code = raw_src if (raw_src and raw_src != raw_code) else None

            mnem = clean_technical_text(ch.get("mnemonic") or ch.get("witsml_channel") or f"WITS_{raw_code}")
            raw_uom = ch.get("uom") or ch.get("unit") or "unitless"
            uom = clean_technical_text(raw_uom, upper=False) or "unitless"
            desc = str(ch.get("description") or "").strip()
            idx_role = normalize_index_role(ch.get("index_role"))
            if idx_role == "none":
                if ch.get("depth_index") == "Present":
                    idx_role = "depth"
                elif ch.get("time_index") in ("Date Time", "Present"):
                    idx_role = "time"

            try:
                offset_val = float(ch.get("offset", 0.0) or 0.0)
            except (ValueError, TypeError):
                offset_val = 0.0

            clean_channels.append({
                "channel": raw_code, "source_channel": source_code,
                "mnemonic": mnem, "uom": uom, "description": desc,
                "index_role": idx_role if idx_role != "none" else "",
                "offset": offset_val
            })

        if ext == ".json":
            payload = {
                "version": "2.0",
                "tab_name": str(tab_name).strip() or "General",
                "channels": clean_channels
            }
            with open(file_path, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2, ensure_ascii=False)
            return True
        else:
            with open(file_path, "w", newline="", encoding="utf-8-sig") as f:
                writer = csv.writer(f)
                writer.writerow(["channel", "source_channel", "mnemonic", "uom", "description", "index_role", "offset"])
                for c in clean_channels:
                    writer.writerow([
                        c["channel"], c["source_channel"] or "", c["mnemonic"],
                        c["uom"], c["description"], c["index_role"], c["offset"]
                    ])
            return True

    def import_mappings(self, file_path: str) -> Tuple[bool, str, Dict[str, Any]]:
        if not os.path.exists(file_path):
            return False, f"El archivo '{file_path}' no existe.", {}
        ext = os.path.splitext(file_path)[1].lower()
        channels = []
        tab_name = "General"

        try:
            if ext == ".json":
                with open(file_path, "r", encoding="utf-8-sig") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    tab_name = str(data.get("tab_name", "General")).strip()
                    raw_list = data.get("channels", [])
                elif isinstance(data, list):
                    raw_list = data
                else:
                    return False, "Estructura JSON inválida.", {}

                for item in raw_list:
                    ch_code = normalize_channel_code(item.get("channel") or item.get("wits0_channel") or item.get("code"))
                    if not ch_code:
                        continue
                    src_code = normalize_channel_code(item.get("source_channel") or item.get("source_code") or item.get("source_raw_mnemonic"))
                    if src_code == ch_code:
                        src_code = None

                    mnem = clean_technical_text(item.get("mnemonic") or item.get("witsml_channel") or f"WITS_{ch_code}")
                    uom = clean_technical_text(item.get("uom") or item.get("unit") or "unitless", upper=False) or "unitless"
                    desc = str(item.get("description", "")).strip()
                    idx_role = normalize_index_role(item.get("index_role"))
                    try:
                        offset_val = float(item.get("offset", 0.0) or 0.0)
                    except (ValueError, TypeError):
                        offset_val = 0.0

                    channels.append({
                        "channel": ch_code, "source_channel": src_code,
                        "mnemonic": mnem, "uom": uom, "description": desc,
                        "index_role": idx_role, "offset": offset_val
                    })
            else:
                with open(file_path, "r", encoding="utf-8-sig") as f:
                    reader = csv.DictReader(f)
                    for row in reader:
                        clean_row = {k.strip().lower(): (v.strip() if v else "") for k, v in row.items() if k}
                        ch_code = normalize_channel_code(clean_row.get("channel") or clean_row.get("wits0_channel", ""))
                        if not ch_code:
                            continue
                        src_code = normalize_channel_code(clean_row.get("source_channel", ""))
                        if src_code == ch_code:
                            src_code = None
                        mnem = clean_technical_text(clean_row.get("mnemonic") or f"WITS_{ch_code}")
                        uom = clean_technical_text(clean_row.get("uom") or "unitless", upper=False) or "unitless"
                        desc = str(row.get("description") or row.get("Description") or "").strip()
                        idx_role = normalize_index_role(clean_row.get("index_role", ""))
                        try:
                            offset_val = float(clean_row.get("offset", 0.0) or 0.0)
                        except (ValueError, TypeError):
                            offset_val = 0.0

                        channels.append({
                            "channel": ch_code, "source_channel": src_code,
                            "mnemonic": mnem, "uom": uom, "description": desc,
                            "index_role": idx_role, "offset": offset_val
                        })
        except Exception as ex:
            return False, f"Error al procesar el archivo: {str(ex)}", {}

        return True, f"Se importaron {len(channels)} canales correctamente.", {
            "tab_name": tab_name, "channels": channels
        }