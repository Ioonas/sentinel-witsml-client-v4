"""Genera features/channel_mapping/domain/witsml_conversions.json desde witsmlUnitDict.xml.

Uso: python3 tools/gen_conversions.py <ruta a ancillary/witsmlUnitDict.xml>
Cada unidad queda como [unidad base, A, B, C], con valor_base = (A + B·x) / C.
Se omiten las fórmulas no lineales (D ≠ 0) y las unidades obsoletas.
"""
import json
import sys
from pathlib import Path

from lxml import etree

OUT = Path(__file__).resolve().parents[1] / "features/channel_mapping/domain/witsml_conversions.json"


def _text(node, name):
    found = node.find(f"{{*}}{name}")
    return float(found.text) if found is not None else None


def main(src: str) -> None:
    root = etree.parse(src).getroot()
    out = {}
    for uom in root.iter("{*}UnitOfMeasure"):
        symbol = uom.find("{*}CatalogSymbol")
        if symbol is None or uom.find("{*}Deprecated") is not None:
            continue
        if uom.find("{*}BaseUnit") is not None:  # la unidad base convierte a sí misma
            out[symbol.text] = [symbol.text, 0.0, 1.0, 1.0]
            continue
        conv = uom.find("{*}ConversionToBaseUnit")
        if conv is None:
            continue
        base = conv.get("baseUnit")
        if conv.find("{*}Factor") is not None:
            out[symbol.text] = [base, 0.0, _text(conv, "Factor"), 1.0]
        elif conv.find("{*}Fraction") is not None:
            frac = conv.find("{*}Fraction")
            out[symbol.text] = [base, 0.0, _text(frac, "Numerator"), _text(frac, "Denominator")]
        elif conv.find("{*}Formula") is not None:
            f = conv.find("{*}Formula")
            if (_text(f, "D") or 0.0) == 0.0:
                out[symbol.text] = [base, _text(f, "A"), _text(f, "B"), _text(f, "C")]
    OUT.write_text(json.dumps({"source": "WITSML 1.4.1.1 ancillary/witsmlUnitDict.xml", "units": out},
                              ensure_ascii=False, separators=(",", ":")))
    print(f"{len(out)} unidades → {OUT}")


if __name__ == "__main__":
    main(sys.argv[1])
