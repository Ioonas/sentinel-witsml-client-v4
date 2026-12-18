"""
Datos listos para dibujar: pistas de log, puntos de survey e intervalos de mudLog.

Todo es puro (sin Qt) para probarlo sin interfaz. La presentación solo escala y pinta.
"""
from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Optional, Sequence, Tuple

from features.witsml_transmission.domain.readers import LogData, Station
from features.witsml_transmission.domain.survey import SurveyRow, flagged_stations, minimum_curvature

DEFAULT_CURVES = 4
MAX_ROWS = 20_000


@dataclass
class Track:
    mnemonic: str
    unit: str
    values: List[Optional[float]]
    lo: Optional[float]
    hi: Optional[float]


@dataclass
class LogView:
    index_name: str
    index_unit: str
    time_index: bool
    index: List[float]
    tracks: List[Track]
    truncated: bool = False
    available: List[str] = field(default_factory=list)  # todas las curvas no índice, para elegir


def _number(text: str) -> Optional[float]:
    try:
        value = float(text)
    except (TypeError, ValueError):
        return None
    return value if value == value else None  # NaN cuenta como hueco


def _epoch(text: str) -> Optional[float]:
    try:
        return datetime.fromisoformat(text.strip().replace("Z", "+00:00")).timestamp()
    except (AttributeError, ValueError):
        return None


def log_view(data: LogData, curves: Sequence[str] = (), max_rows: int = MAX_ROWS) -> LogView:
    """Índice numérico (o epoch si es de tiempo) y una pista por curva pedida (por defecto, las 4 primeras)."""
    mnemonics = list(data.mnemonics)
    rows = data.rows[-max_rows:] if len(data.rows) > max_rows else data.rows
    first = next((r[0] for r in rows if r and r[0]), "")
    time_index = _number(first) is None and _epoch(first) is not None
    parse = _epoch if time_index else _number
    keep = [(i, parse(r[0] if r else "")) for i, r in enumerate(rows)]
    keep = sorted(((i, x) for i, x in keep if x is not None), key=lambda t: t[1])  # logs decrecientes también
    available = mnemonics[1:]
    chosen = [c for c in curves if c in available] or available[:DEFAULT_CURVES]
    tracks = []
    for name in chosen:
        col = mnemonics.index(name)
        values = [_number(rows[i][col]) if col < len(rows[i]) else None for i, _ in keep]
        nums = [v for v in values if v is not None]
        tracks.append(Track(name, data.units[col] if col < len(data.units) else "", values,
                            min(nums) if nums else None, max(nums) if nums else None))
    return LogView(mnemonics[0] if mnemonics else "", data.units[0] if data.units else "", time_index,
                   [x for _, x in keep], tracks, len(data.rows) > max_rows, available)


def decimate(index: Sequence[float], values: Sequence[Optional[float]], pixels: int,
             ) -> List[Tuple[float, Optional[float], Optional[float]]]:
    """(índice, mín., máx.) por franja: con más filas que píxeles se dibuja un trazo por franja sin perder picos."""
    n = len(index)
    if n <= pixels or pixels <= 0:
        return [(index[i], values[i], values[i]) for i in range(n)]
    out = []
    step = n / pixels
    for k in range(pixels):
        a, b = int(k * step), int((k + 1) * step)
        chunk = [v for v in values[a:b] if v is not None]
        out.append((index[a], min(chunk) if chunk else None, max(chunk) if chunk else None))
    return out


_TIME_STEPS = (1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200, 10800, 21600, 43200, 86400)


def nice_ticks(lo: float, hi: float, target: int = 6, time_index: bool = False) -> List[float]:
    """Marcas redondas dentro de [lo, hi]: 1-2-5 × 10^n, o pasos de reloj si el índice es de tiempo."""
    import math
    span = hi - lo
    if span <= 0:
        return [lo]
    raw = span / target
    if time_index:
        step = min(_TIME_STEPS, key=lambda st: abs(st - raw)) if raw <= 86400 else math.ceil(raw / 86400) * 86400
    else:
        mag = 10 ** math.floor(math.log10(raw))
        step = min((m * mag for m in (1, 2, 5, 10)), key=lambda st: abs(st - raw))  # el paso redondo más cercano
    first = math.ceil(lo / step) * step
    count = int((hi - first) / step + 1e-9) + 1
    return [round(first + k * step, 10) for k in range(count)]


def survey_points(stations: Sequence[Station], uom: str = "m"):
    """Puntos (N/S, E/W, TVD, sección vertical) y estaciones con dogleg alto; lo que falte se calcula."""
    def num(s: Station, key: str) -> Optional[float]:
        return _number(s.values.get(key, ""))

    rows = [SurveyRow(md=s.md if s.md is not None else 0.0, incl=num(s, "incl") or 0.0, azi=num(s, "azi") or 0.0,
                      tvd=num(s, "tvd"), ns=num(s, "dispNs"), ew=num(s, "dispEw"), vsec=num(s, "vertSect"),
                      dls=num(s, "dls"), uid=s.uid)
            for s in sorted(stations, key=lambda s: s.md if s.md is not None else 0.0)]
    filled = minimum_curvature(rows, uom)
    points = [(r.ns or 0.0, r.ew or 0.0, r.tvd or 0.0, r.vsec or 0.0) for r in filled]
    return points, set(flagged_stations(filled, uom))


@dataclass
class Interval:
    top: float
    base: float
    lith: List[Tuple[str, float]]
    description: str


def mudlog_intervals(stations: Sequence[Station]) -> List[Interval]:
    out = []
    for s in stations:
        top, base = _number(s.values.get("mdTop", "")), _number(s.values.get("mdBottom", ""))
        if top is None:
            continue
        lith, notes = [], []
        for part in filter(None, s.values.get("lithologies", "").split("\x1e")):
            kind, pct, desc = (part.split("\x1f") + ["", "", ""])[:3]
            lith.append((kind, _number(pct) or 0.0))
            if desc:
                notes.append(desc)
        if s.values.get("description"):
            notes.insert(0, s.values["description"])
        out.append(Interval(top, base if base is not None else top, lith, " · ".join(notes)))
    return sorted(out, key=lambda i: i.top)


_LITH = (  # (fragmentos en inglés o español, color, nombre en español)
    (("sand", "arenisca", "arena"), "#E3C565", "Arenisca"),
    (("shale", "lutita"), "#7A8B6F", "Lutita"),
    (("clay", "arcill"), "#A1887F", "Arcilla"),
    (("silt", "limolita"), "#BCAAA4", "Limolita"),
    (("lime", "caliza", "carbonat"), "#7FB3D5", "Caliza"),
    (("dolom",), "#B39DDB", "Dolomía"),
    (("salt", "halite", "sal", "anhydr", "anhidr", "gyps", "yeso"), "#D5E3EA", "Evaporita"),
    (("coal", "carb"), "#4A4F55", "Carbón"),
)
UNKNOWN = "#8C96A0"


def _lith(kind: str):
    low = (kind or "").lower()
    return next((entry for entry in _LITH if any(k in low for k in entry[0])), None)


def lith_color(kind: str) -> str:
    entry = _lith(kind)
    return entry[1] if entry else UNKNOWN


def lith_name(kind: str) -> str:
    """Nombre en español de la litología (el servidor suele mandarla en inglés); si no se conoce, tal cual."""
    if not (kind or "").strip():
        return "Sin tipo"
    entry = _lith(kind)
    return entry[2] if entry else kind
