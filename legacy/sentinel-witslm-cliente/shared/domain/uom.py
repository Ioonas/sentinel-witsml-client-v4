"""
shared/domain/uom.py
Motor puro de validación dimensional y conversión de unidades de medida (UOM) WITSML.
Dominio puro: libre de dependencias de interfaz gráfica (PySide6) y base de datos.
"""
from typing import Dict, Any, Optional, Tuple

# Constante de valor nulo estándar en protocolos de perforación
NULL_WITS_VALUE = -999.25

# Diccionario maestro de unidades WITSML con metadatos de conversión a SI
# Estructura: código: {"name": str, "base": str, "factor": float, "offset": float}
WITSML_UOMS: Dict[str, Dict[str, Any]] = {
    # Longitud / Profundidad (Base SI: m)
    "m": {"name": "Metro", "base": "m", "factor": 1.0, "offset": 0.0},
    "ft": {"name": "Pie", "base": "m", "factor": 0.3048, "offset": 0.0},
    "in": {"name": "Pulgada", "base": "m", "factor": 0.0254, "offset": 0.0},
    "cm": {"name": "Centímetro", "base": "m", "factor": 0.01, "offset": 0.0},
    "mm": {"name": "Milímetro", "base": "m", "factor": 0.001, "offset": 0.0},
    "km": {"name": "Kilómetro", "base": "m", "factor": 1000.0, "offset": 0.0},
    "yd": {"name": "Yarda", "base": "m", "factor": 0.9144, "offset": 0.0},

    # Presión (Base SI: Pa)
    "Pa": {"name": "Pascal", "base": "Pa", "factor": 1.0, "offset": 0.0},
    "kPa": {"name": "Kilopascal", "base": "Pa", "factor": 1000.0, "offset": 0.0},
    "MPa": {"name": "Megapascal", "base": "Pa", "factor": 1000000.0, "offset": 0.0},
    "bar": {"name": "Bar", "base": "Pa", "factor": 100000.0, "offset": 0.0},
    "psi": {"name": "Libra por pulgada cuadrada", "base": "Pa", "factor": 6894.757, "offset": 0.0},
    "atm": {"name": "Atmósfera estándar", "base": "Pa", "factor": 101325.0, "offset": 0.0},

    # Caudal / GPM (Base SI: m3/s)
    "m3/s": {"name": "Metro cúbico por segundo", "base": "m3/s", "factor": 1.0, "offset": 0.0},
    "L/min": {"name": "Litro por minuto", "base": "m3/s", "factor": 1.666667e-5, "offset": 0.0},
    "gal[US]/min": {"name": "Galón US por minuto (GPM)", "base": "m3/s", "factor": 6.30902e-5, "offset": 0.0},
    "bbl/d": {"name": "Barril por día", "base": "m3/s", "factor": 1.840131e-6, "offset": 0.0},
    "bbl/min": {"name": "Barril por minuto", "base": "m3/s", "factor": 2.649788e-3, "offset": 0.0},

    # Temperatura (Base SI: K)
    "K": {"name": "Kelvin", "base": "K", "factor": 1.0, "offset": 0.0},
    "degC": {"name": "Grado Celsius", "base": "K", "factor": 1.0, "offset": 273.15},
    "degF": {"name": "Grado Fahrenheit", "base": "K", "factor": 5.0 / 9.0, "offset": 459.67},

    # Fuerza / Gancho (Base SI: N)
    "N": {"name": "Newton", "base": "N", "factor": 1.0, "offset": 0.0},
    "kN": {"name": "Kilonewton", "base": "N", "factor": 1000.0, "offset": 0.0},
    "daN": {"name": "Decanewton", "base": "N", "factor": 10.0, "offset": 0.0},
    "lbf": {"name": "Libra fuerza", "base": "N", "factor": 4.448222, "offset": 0.0},
    "klbf": {"name": "Kilolibra fuerza (kips)", "base": "N", "factor": 4448.222, "offset": 0.0},
    "tonf[US]": {"name": "Tonelada fuerza US", "base": "N", "factor": 8896.443, "offset": 0.0},

    # Torque (Base SI: J)
    "J": {"name": "Joule (N·m)", "base": "J", "factor": 1.0, "offset": 0.0},
    "N.m": {"name": "Newton metro", "base": "J", "factor": 1.0, "offset": 0.0},
    "kN.m": {"name": "Kilonewton metro", "base": "J", "factor": 1000.0, "offset": 0.0},
    "lbf.ft": {"name": "Libra pie", "base": "J", "factor": 1.355818, "offset": 0.0},
    "klbf.ft": {"name": "Kilolibra pie", "base": "J", "factor": 1355.818, "offset": 0.0},

    # Densidad de Lodo (Base SI: kg/m3)
    "kg/m3": {"name": "Kilogramo por metro cúbico", "base": "kg/m3", "factor": 1.0, "offset": 0.0},
    "g/cm3": {"name": "Gramo por centímetro cúbico", "base": "kg/m3", "factor": 1000.0, "offset": 0.0},
    "lbm/gal[US]": {"name": "Libra por galón (PPG)", "base": "kg/m3", "factor": 119.8264, "offset": 0.0},
    "sg": {"name": "Gravedad específica", "base": "kg/m3", "factor": 1000.0, "offset": 0.0},

    # Velocidad de Perforación / ROP (Base SI: m/s)
    "m/s": {"name": "Metro por segundo", "base": "m/s", "factor": 1.0, "offset": 0.0},
    "m/h": {"name": "Metro por hora", "base": "m/s", "factor": 1.0 / 3600.0, "offset": 0.0},
    "ft/h": {"name": "Pie por hora", "base": "m/s", "factor": 0.3048 / 3600.0, "offset": 0.0},
    "ft/min": {"name": "Pie por minuto", "base": "m/s", "factor": 0.3048 / 60.0, "offset": 0.0},

    # Frecuencia Angular / RPM (Base SI: rad/s)
    "rad/s": {"name": "Radián por segundo", "base": "rad/s", "factor": 1.0, "offset": 0.0},
    "rpm": {"name": "Revoluciones por minuto", "base": "rad/s", "factor": 0.1047198, "offset": 0.0},
    "Hz": {"name": "Hertz (1/s)", "base": "rad/s", "factor": 6.283185, "offset": 0.0},

    # Tiempo (Base SI: s)
    "s": {"name": "Segundo", "base": "s", "factor": 1.0, "offset": 0.0},
    "min": {"name": "Minuto", "base": "s", "factor": 60.0, "offset": 0.0},
    "h": {"name": "Hora", "base": "s", "factor": 3600.0, "offset": 0.0},
    "d": {"name": "Día", "base": "s", "factor": 86400.0, "offset": 0.0},

    # Rayos Gamma / Petrofísica (Base SI: gAPI)
    "gAPI": {"name": "Unidades Gamma API", "base": "gAPI", "factor": 1.0, "offset": 0.0},

    # Adimensional
    "unitless": {"name": "Adimensional", "base": "unitless", "factor": 1.0, "offset": 0.0},
    "%": {"name": "Porcentaje", "base": "unitless", "factor": 0.01, "offset": 0.0},
    "ppm": {"name": "Partes por millón", "base": "unitless", "factor": 1e-6, "offset": 0.0}
}

# Diccionario de alias robusto para normalizar texto libre
UOM_ALIASES: Dict[str, str] = {
    # Presión
    "kpa": "kPa", "kilopascal": "kPa", "kilopascals": "kPa",
    "pa": "Pa", "pascal": "Pa",
    "mpa": "MPa", "megapascal": "MPa",
    "psi": "psi", "lbf/in2": "psi", "lb/in2": "psi",
    "bar": "bar", "bars": "bar",

    # Longitud
    "m": "m", "metro": "m", "metros": "m", "meter": "m", "meters": "m",
    "ft": "ft", "pie": "ft", "pies": "ft", "foot": "ft", "feet": "ft",
    "in": "in", "pulgada": "in", "pulgadas": "in", "inch": "in", "inches": "in",
    "mm": "mm", "milimetro": "mm", "millimeter": "mm",

    # Caudal
    "gpm": "gal[US]/min", "gal/min": "gal[US]/min", "g/m": "gal[US]/min",
    "lpm": "L/min", "l/min": "L/min", "litro/min": "L/min",
    "bbl/min": "bbl/min", "bpm": "bbl/min", "bpd": "bbl/d",

    # Densidad
    "ppg": "lbm/gal[US]", "lb/gal": "lbm/gal[US]", "lbm/gal": "lbm/gal[US]",
    "g/cc": "g/cm3", "gr/cc": "g/cm3", "g/cm3": "g/cm3",
    "sg": "sg", "ge": "sg",

    # Temperatura
    "c": "degC", "degc": "degC", "celsius": "degC", "°c": "degC",
    "f": "degF", "degf": "degF", "fahrenheit": "degF", "°f": "degF",
    "k": "K", "kelvin": "K",

    # ROP / Velocidad
    "m/h": "m/h", "m/hr": "m/h", "mt/h": "m/h",
    "ft/h": "ft/h", "ft/hr": "ft/h", "fph": "ft/h",

    # Fuerza
    "kn": "kN", "knewton": "kN",
    "klbf": "klbf", "kips": "klbf", "kip": "klbf",
    "klbs": "klbf", "ton": "tonf[US]",

    # Torque
    "kn.m": "kN.m", "knm": "kN.m", "kn*m": "kN.m",
    "lbf.ft": "lbf.ft", "lb.ft": "lbf.ft", "ft.lbs": "lbf.ft", "ft-lbs": "lbf.ft",
    "klbf.ft": "klbf.ft", "kft.lbs": "klbf.ft",

    # Otros
    "rpm": "rpm", "rev/min": "rpm",
    "api": "gAPI", "gapi": "gAPI",
    "adim": "unitless", "none": "unitless", "sin unidad": "unitless", "-": "unitless"
}

# Catálogo de familias físicas para el asistente de unidades desconocidas
PHYSICAL_DIMENSIONS: Dict[str, Dict[str, str]] = {
    "Longitud / Profundidad": {"base": "m", "canonical": "m", "desc": "Distancia, desplazamiento o profundidad medida/vertical"},
    "Presión": {"base": "Pa", "canonical": "kPa", "desc": "Presión hidrostática, presión de bomba o manométrica"},
    "Caudal": {"base": "m3/s", "canonical": "gal[US]/min", "desc": "Gasto o flujo volumétrico de lodo"},
    "Densidad": {"base": "kg/m3", "canonical": "lbm/gal[US]", "desc": "Peso del lodo o masa específica de fluidos"},
    "Temperatura": {"base": "K", "canonical": "degC", "desc": "Temperatura de entrada/salida o fondo de pozo"},
    "Velocidad de Perforación (ROP)": {"base": "m/s", "canonical": "m/h", "desc": "Tasa de penetración mecánica de la barrena"},
    "Fuerza / Gancho": {"base": "N", "canonical": "klbf", "desc": "Carga sobre gancho (Hookload) o peso sobre barrena (WOB)"},
    "Torque": {"base": "J", "canonical": "kN.m", "desc": "Momento de torsión en mesa rotaria o top drive"},
    "Velocidad Rotacional": {"base": "rad/s", "canonical": "rpm", "desc": "Revoluciones por minuto de la sarta"},
    "Tiempo": {"base": "s", "canonical": "s", "desc": "Duración, cronometría o intervalos temporales"},
    "Petrofísica / Gamma": {"base": "gAPI", "canonical": "gAPI", "desc": "Lecturas de registros de rayos gamma"},
    "Adimensional": {"base": "unitless", "canonical": "unitless", "desc": "Factores de cálculo, concentraciones o porcentajes"}
}


def normalize_uom_alias(raw_uom: str) -> str:
    """Normaliza cadenas de texto libre contra el diccionario de alias WITSML."""
    if not raw_uom:
        return "unitless"
    clean = str(raw_uom).strip()
    clean_lower = clean.lower()
    return UOM_ALIASES.get(clean_lower, clean)


def validate_uom(uom_str: str) -> Tuple[bool, str]:
    """Valida y normaliza una unidad contra el catálogo estándar."""
    normalized = normalize_uom_alias(uom_str)
    if normalized in WITSML_UOMS:
        return True, normalized
    return False, normalized


def register_custom_uom_alias(custom_uom: str, target_canonical_uom: str) -> bool:
    """Permite registrar en tiempo de ejecución un alias mapeado por el operador."""
    ok, canonical = validate_uom(target_canonical_uom)
    if not ok:
        return False
    UOM_ALIASES[custom_uom.strip().lower()] = canonical
    return True


def convert_value(val: Any, src_uom: str, dst_uom: str) -> Optional[float]:
    """
    Convierte un valor escalar entre dos unidades dimensionalmente compatibles.
    Invariante: Preserva los valores nulos estándar (-999.25) sin aplicar factores.
    """
    if val is None:
        return None

    try:
        f_val = float(val)
    except (ValueError, TypeError):
        return None

    # Invarianza de nulos: -999.25 no se transforma matemáticamente
    if abs(f_val - NULL_WITS_VALUE) < 1e-4:
        return NULL_WITS_VALUE

    ok_src, norm_src = validate_uom(src_uom)
    ok_dst, norm_dst = validate_uom(dst_uom)

    # Unidad desconocida o fuera de catálogo: no se puede garantizar la conversión.
    if not ok_src or not ok_dst:
        return None

    if norm_src == norm_dst:
        return f_val

    def_src = WITSML_UOMS[norm_src]
    def_dst = WITSML_UOMS[norm_dst]

    # Bloqueo de incompatibilidad dimensional (m -> psi, etc.).
    if def_src["base"] != def_dst["base"]:
        return None

    # Conversión a SI y luego a destino
    # Formula afín: V_si = (V + offset_src) * factor_src
    #               V_dst = (V_si / factor_dst) - offset_dst
    try:
        val_si = (f_val + def_src["offset"]) * def_src["factor"]
        val_dst = (val_si / def_dst["factor"]) - def_dst["offset"]
        return val_dst
    except ZeroDivisionError:
        return None