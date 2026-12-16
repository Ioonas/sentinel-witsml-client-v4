"""
Genera features/channel_mapping/domain/wits_catalog.json: el catálogo WITS estándar (25 registros).

Fuentes (en docs/referencia/):
- wits_erdosmiller_tablas.json: tablas de canales de los 25 registros, extraídas de
  https://info.erdosmiller.com/blog/wits-wellsite-information-transfer-specification-fundamentals
  (en: inglés, es: la versión en español del mismo sitio, traducción automática).
- wits_catalog_usuario.json: catálogo del usuario con descripciones en español revisadas
  (registros 1-4, 6 y 7); tiene prioridad sobre la traducción automática.

Uso: python tools/gen_wits_catalog.py
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REF = ROOT / "docs" / "referencia"
OUT = ROOT / "features" / "channel_mapping" / "domain" / "wits_catalog.json"

# Unidad WITS → (unidad WITSML 1.4.1.1, nota). Una unidad sin equivalente queda vacía con su nota.
UNITS = {
    "M": "m", "F": "ft", "KLB": "klbf", "KPA": "kPa", "PSI": "psi", "M/S": "m/s", "FPM": "ft/min",
    "KGM3": "kg/m3", "PPG": "lbm/galUS", "KNM": "kN.m", "KFLB": "kft.lbf", "SEC": "s", "M3": "m3",
    "BBL": "bbl", "%": "%", "L/M": "L/min", "GPM": "galUS/min", "DEG": "dega", "SPM": "1/min",
    "M/HR": "m/h", "F/HR": "ft/h", "RPM": "rpm", "DEGC": "degC", "DEGF": "degF", "MMHO": "mmho/m",
    "KW": "kW", "HP": "hp", "DGHM": "dega/30m", "DGHF": "dega/100ft", "HR": "h", "CP": "cP", "PA": "Pa",
    "KWM2": "kW/m2", "HSI": "hp/in2", "LB": "lbm", "FPS": "ft/s", "API": "gAPI", "BPD": "bbl/d",
    "BPM": "bbl/min", "G/CC": "g/cm3", "I/32": "in/32", "IHG": "inHg(60F)", "IN": "in", "KF/H": "kft/h",
    "KG/M": "kg/m", "KPH": "km/h", "LB/F": "lbm/ft", "M3/D": "m3/d", "M3/M": "m3/min", "MCF": "1000ft3",
    "MCFD": "1000ft3/d", "MCMD": "1000m3/d", "MD": "mD", "MEHG": "mmHg(0C)", "MG/L": "mg/L", "MM": "mm",
    "MM2": "mm2", "MPH": "mi/h", "OHMM": "ohm.m", "PPB": "lbm/bbl", "PPM": "ppm", "S/L": "s/L",
    "S/QT": "s/qtUS", "SQIN": "in2", "V": "V", "MLML": "mL/mL",
    # Kilodecanewton (10 kN): no está en el diccionario WITSML; llega como kdaN y se envía en kN (×10).
    "KDN": "kN",
}
SOURCE_UNITS = {"KDN": "kdaN"}
NO_EQUIVALENT = {"MCM": "miles de m³", "B/ST": "barriles por lingada", "M3ST": "m³ por lingada",
                 "C/30": "cuentas por 30 s", "PHSF": "sin definir en la fuente", "$": "moneda",
                 "$/F": "moneda por pie", "$/M": "moneda por metro"}


def _unit(code: str):
    code = code.strip()
    if code in ("", "---", "----", "---- -"):
        return "", "", ""
    if code in UNITS:
        return UNITS[code], SOURCE_UNITS.get(code, UNITS[code]), ""
    return "", "", f"Unidad WITS {code} ({NO_EQUIVALENT.get(code, 'sin equivalente')}) sin equivalente WITSML"


def main() -> None:
    pages = json.loads((REF / "wits_erdosmiller_tablas.json").read_text(encoding="utf-8"))
    user = json.loads((REF / "wits_catalog_usuario.json").read_text(encoding="utf-8"))
    es_user = {i["code"]: i["description_es"] for r in user["records"] for i in r.get("items", [])}
    names = {r["record_id"]: (r["name"], r["name_es"], r.get("trigger", "")) for r in user["records"]}
    es_page = {f"{int(rec):02d}{int(row[0]):02d}": row[1] for rec, rows in pages["es"].items() for row in rows}
    channels = []
    for rec, rows in sorted(pages["en"].items(), key=lambda kv: int(kv[0])):
        for row in rows:
            item, desc, long_m, short_m, typ, length, metric, fps = row
            code = f"{int(rec):02d}{int(item):02d}"
            unit, source_unit, note = _unit(metric)
            fps_unit, fps_source, fps_note = _unit(fps)
            channels.append({
                "code": code, "record": int(rec), "item": int(item), "mnemonic": short_m.strip(),
                "long_mnemonic": long_m.strip(), "description": desc.strip(),
                "description_es": es_user.get(code) or es_page.get(code, "").strip(),
                "es_reviewed": code in es_user, "type": typ.strip(), "length": int(length or 0),
                "wits_metric": metric.strip(), "wits_fps": fps.strip(),
                "unit": unit, "source_unit": source_unit, "unit_fps": fps_unit, "source_unit_fps": fps_source,
                "note": note or fps_note, "spare": long_m.strip().upper().startswith("SPARE"),
            })
    records = [{"record": rid, "name": n, "name_es": es, "trigger": trig} for rid, (n, es, trig) in sorted(names.items())]
    OUT.write_text(json.dumps({"standard": "WITS (Wellsite Information Transfer Specification)",
                               "sources": ["erdosmiller.com (25 registros)", "catálogo del usuario (español revisado)"],
                               "records": records, "channels": channels}, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    print(f"{len(channels)} canales ({sum(not c['spare'] for c in channels)} sin reserva) → {OUT}")


if __name__ == "__main__":
    main()
