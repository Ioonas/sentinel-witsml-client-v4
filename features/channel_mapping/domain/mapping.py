"""
Mapeo de canales WITS0 a curvas de un log WITSML. Dominio puro.

Un perfil define la curva índice (profundidad o tiempo) y los canales: cada
código WITS0 se convierte en una curva. El valor enviado sigue la regla
«llega en → se envía en → offset»: se convierte de la unidad del equipo a la
de la curva y después se suma el offset (calibración, en la unidad que se envía). `build_row` convierte una trama en una fila del log y
`RowBatcher` acumula filas en orden y las entrega en lotes que respetan los
límites del servidor.
"""
import math
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from enum import Enum
from collections import Counter
from typing import Dict, List, Optional, Sequence, Tuple

from features.channel_mapping.domain.catalog import SERVICE_PROFILES, WITS0_CATALOG, source_unit as catalog_unit
from features.channel_mapping.domain.conversion import can_convert, conversion, convert, sources_for
from features.witsml_transmission.domain import units
from shared.licensing import AllowAllGate, LicenseGate, Module

_ALLOW_ALL = AllowAllGate()

FORBIDDEN_MNEMONIC_CHARS = set("'\"<>/\\&, ")


class TimeSource(str, Enum):
    CLOCK = "clock"                     # hora de recepción en el equipo
    EPOCH_CODE = "epoch_code"           # código WITS0 con segundos desde 1970 (UTC)
    DATE_TIME_CODES = "date_time_codes"  # códigos de fecha AAMMDD y hora HHMMSS (UTC según WITS)


@dataclass
class ChannelMapping:
    code: str
    mnemonic: str
    unit: str = ""                  # «Se envía en»: unidad de la curva
    factor: float = 1.0             # heredado de perfiles anteriores; los perfiles nuevos no lo usan
    offset: float = 0.0             # calibración, en la unidad que se envía
    enabled: bool = True
    description: str = ""
    source_unit: str = ""           # «Llega en»; vacío: llega en la misma unidad que se envía
    # Rango válido del valor enviado (en «Se envía en»); fuera de él se envía nulo. None: sin límite.
    valid_min: Optional[float] = None
    valid_max: Optional[float] = None

    def __post_init__(self) -> None:
        if self.source_unit == self.unit:
            self.source_unit = ""  # llegar en la unidad que se envía es no convertir

    @property
    def converts(self) -> bool:
        return bool(self.source_unit and self.unit and self.source_unit != self.unit)

    def in_range(self, value: float) -> bool:
        return ((self.valid_min is None or value >= self.valid_min)
                and (self.valid_max is None or value <= self.valid_max))

    def sent_value(self, raw: float) -> Optional[float]:
        """Llega en → se envía en → offset. None si la conversión no es posible."""
        value = raw * self.factor
        if self.converts:
            value = convert(value, self.source_unit, self.unit)
            if value is None:
                return None
        return value + self.offset


def migrate_channel(c: ChannelMapping) -> ChannelMapping:
    """
    Pasa un canal con factor (perfiles anteriores) a «llega en → se envía en → offset» si el factor
    es una conversión de unidad conocida; el valor enviado no cambia. Si no lo es, lo deja igual.
    """
    if c.factor == 1.0 or c.source_unit or not c.unit:
        return c
    first = [u for u in (catalog_unit(c.code), WITS0_CATALOG.get(c.code, ("", "", ""))[1]) if u]
    for u in [*first, *sources_for(c.unit)]:
        pair = conversion(u, c.unit) if u != c.unit else None
        if pair and abs(pair[0] - c.factor) <= 1e-12 * abs(c.factor):
            return replace(c, source_unit=u, factor=1.0, offset=c.offset - pair[1])
    return c


def migrate_profile(p: "MappingProfile") -> "MappingProfile":
    return replace(p, channels=[migrate_channel(c) for c in p.channels])


@dataclass
class MappingProfile:
    name: str
    index_kind: str                 # "depth" | "time"
    index_code: str                 # código WITS0 del índice (vacío si el tiempo viene del reloj)
    index_mnemonic: str
    index_unit: str
    channels: List[ChannelMapping] = field(default_factory=list)
    time_source: TimeSource = TimeSource.CLOCK
    date_code: str = ""             # solo para DATE_TIME_CODES
    # Especificación WITS (ítems RR05/RR06): fecha y hora en UTC. Algunos equipos
    # envían hora local; para ellos se desactiva y se usa la zona del equipo.
    date_time_utc: bool = True

    @property
    def is_time(self) -> bool:
        return self.index_kind == "time"

    def active(self) -> List[ChannelMapping]:
        return [c for c in self.channels if c.enabled]

    def only(self, mnemonics: Sequence[str]) -> "MappingProfile":
        """Perfil con exactamente esos canales, todos habilitados. Lista vacía: sin canales (no «todos»)."""
        wanted = set(mnemonics)
        return replace(self, channels=[replace(c, enabled=True) for c in self.channels if c.mnemonic in wanted])

    def subset(self, mnemonics: Sequence[str]) -> "MappingProfile":
        """Perfil con solo esos canales (vacío: el perfil completo)."""
        if not mnemonics:
            return self
        wanted = set(mnemonics)
        return replace(self, channels=[c for c in self.channels if c.mnemonic in wanted])

    def mnemonics(self) -> List[str]:
        return [self.index_mnemonic, *[c.mnemonic for c in self.active()]]

    def units(self) -> List[str]:
        return [self.index_unit, *[c.unit for c in self.active()]]

    # ---- validación --------------------------------------------------------

    def _uses_index_code(self) -> bool:
        return not self.is_time or self.time_source != TimeSource.CLOCK

    def errors(self, gate: LicenseGate = _ALLOW_ALL) -> List[str]:
        shared_ok = gate.allows(Module.ADVANCED_ROUTING)
        errors: List[str] = []
        if not self.name.strip():
            errors.append("El perfil necesita un nombre.")
        if self._uses_index_code() and not _is_code(self.index_code):
            errors.append(f"Índice: el código «{self.index_code}» debe tener 4 dígitos.")
        if self.is_time and self.time_source == TimeSource.DATE_TIME_CODES and not _is_code(self.date_code):
            errors.append(f"Índice: el código de fecha «{self.date_code}» debe tener 4 dígitos.")
        if not self.is_time:
            if units.quantity(self.index_unit) != "length" or not units.is_valid(self.index_unit):
                errors.append(f"Índice: la unidad «{self.index_unit}» debe ser de longitud del diccionario WITSML.")
        if not self.active():
            errors.append("Activa al menos un canal además del índice.")
        seen_mnemonics = {self.index_mnemonic.upper()}
        seen_codes = {self.index_code} if self._uses_index_code() else set()
        if self.is_time and self.time_source == TimeSource.DATE_TIME_CODES:
            seen_codes.add(self.date_code)
        for m in [self.index_mnemonic, *[c.mnemonic for c in self.active()]]:
            if not m or set(m) & FORBIDDEN_MNEMONIC_CHARS:
                errors.append(f"Mnemónico «{m}»: vacío o con caracteres no permitidos (' \" < > / \\ & , espacio).")
        for c in self.active():
            if not _is_code(c.code):
                errors.append(f"Canal {c.mnemonic}: el código «{c.code}» debe tener 4 dígitos.")
            elif c.code in seen_codes:
                is_index = self._uses_index_code() and c.code == self.index_code
                if is_index or not shared_ok:
                    what = "es el del índice" if is_index else "está repetido"
                    errors.append(f"Canal {c.mnemonic}: el código {c.code} {what}.")
            seen_codes.add(c.code)
            if c.valid_min is not None and c.valid_max is not None and c.valid_min > c.valid_max:
                errors.append(f"Canal {c.mnemonic}: el rango válido va de {c.valid_min:g} a {c.valid_max:g}; "
                              "el mínimo debe ser menor que el máximo.")
            if c.source_unit and not c.unit:
                errors.append(f"Canal {c.mnemonic}: «Llega en» requiere «Se envía en»; sin ella el canal no se convierte.")
            elif c.converts:
                if not can_convert(c.source_unit, c.unit):
                    errors.append(f"Canal {c.mnemonic}: no se puede convertir {c.source_unit} a {c.unit}.")
                elif not gate.allows(Module.UOM_CONVERSION):
                    errors.append(f"Canal {c.mnemonic}: convertir {c.source_unit} a {c.unit} requiere el "
                                  "módulo de conversión de unidades.")
            if c.mnemonic.upper() in seen_mnemonics:
                errors.append(f"Canal {c.mnemonic}: el mnemónico «{c.mnemonic}» está repetido.")
            seen_mnemonics.add(c.mnemonic.upper())
        return errors

    def warnings(self, gate: LicenseGate = _ALLOW_ALL) -> List[str]:
        """Store API §8.2: el diccionario solo se recomienda para la unidad de curva."""
        out = [f"Canal {c.mnemonic}: la unidad «{c.unit}» no está en el diccionario WITSML; se enviará tal cual."
               for c in self.active() if c.unit and not units.is_valid(c.unit)]
        if self.is_time and self.index_mnemonic.strip().upper() in _DEPTH_INDEX_NAMES:
            out.append(f"El índice es de tiempo pero se llama {self.index_mnemonic}, como una curva de "
                       f"profundidad; el log tendría fechas en {self.index_mnemonic}. Usa TIME u otro nombre.")
        out += [f"Canal {c.mnemonic}: factor heredado ×{c.factor:g}; la calibración ahora solo usa offset. "
                "Revísalo en «Unidad y offset…»." for c in self.active() if c.factor != 1.0]
        if gate.allows(Module.ADVANCED_ROUTING):
            index = self.index_code if self._uses_index_code() else None
            counts = Counter(c.code for c in self.active() if c.code != index)
            for code, n in sorted(counts.items()):
                if n > 1:
                    names = ", ".join(c.mnemonic for c in self.active() if c.code == code)
                    out.append(f"El sensor {code} alimenta varias curvas ({names}); confirma que es intencional.")
        return out


def _is_code(code: str) -> bool:
    return len(code) == 4 and code.isdigit()


# ---- trama → fila -------------------------------------------------------------

# Valor nulo de WITS (el mismo que declaran los logs WITSML de ejemplo: <nullValue>-999.25</nullValue>).
WITS_NULL = -999.25
WITS_NULL_TEXT = "-999.25"


def wits_value(text: Optional[str]) -> Optional[float]:
    """
    Número de una línea WITS0, o None si es nulo. Nulo es -999.25, vacío, NaN, infinito o texto que no
    es número. Un nulo nunca se convierte ni se le suma offset: se envía como celda vacía, que el Store API
    1.4.1.1 trata como nulo en cualquier log (con o sin <nullValue> declarado).
    """
    try:
        value = float(text)
    except (TypeError, ValueError):
        return None
    if math.isnan(value) or math.isinf(value) or abs(value - WITS_NULL) < 1e-9:
        return None
    return value


_number = wits_value


# Fuentes de tiempo con su texto para el operador; lo usan el panel y el asistente.
TIME_SOURCE_CHOICES: List[Tuple["TimeSource", str]] = [
    (TimeSource.CLOCK, "Hora de recepción en este equipo"),
    (TimeSource.EPOCH_CODE, "Código WITS0 con segundos desde 1970 (UTC)"),
    (TimeSource.DATE_TIME_CODES, "Códigos de fecha (AAMMDD) y hora (HHMMSS)"),
]


def index_visibility(is_time: bool, source: "TimeSource") -> Dict[str, bool]:
    """Qué campos del índice se muestran según su tipo y su fuente de tiempo (regla única para ambas vistas)."""
    dates = is_time and source == TimeSource.DATE_TIME_CODES
    return {
        "time_source": is_time,
        "index_code": not is_time or source != TimeSource.CLOCK,
        "date_code": dates,
        "date_time_zone": dates,
        "unit": not is_time,
    }


def parse_offset(text: str) -> Optional[float]:
    """Offset escrito por el operador: acepta coma decimal; vacío es 0; None si no es un número finito."""
    t = (text or "").strip().replace(",", ".")
    if not t:
        return 0.0
    try:
        value = float(t)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


# Nombres por omisión de la curva índice; al cambiar el tipo de índice se cambia uno por otro,
# pero un nombre que escribió el operador se respeta.
DEFAULT_INDEX_MNEMONIC = {"depth": "DMEA", "time": "TIME"}


def review_profile(profile: MappingProfile, depth_offset: float = 0.0) -> Optional[MappingProfile]:
    """
    Perfil del log de repaso de un log de profundidad: índice por hora de llegada, la profundidad como
    curva (con el desfase del destino) y los mismos canales. None si el perfil ya es por tiempo.
    """
    if profile.is_time:
        return None
    depth = ChannelMapping(profile.index_code, profile.index_mnemonic, profile.index_unit, offset=depth_offset,
                           description="Profundidad del log principal")
    return replace(profile, name=f"{profile.name} (repaso)", index_kind="time", index_code="",
                   index_mnemonic=DEFAULT_INDEX_MNEMONIC["time"], index_unit="", time_source=TimeSource.CLOCK,
                   date_code="", channels=[depth, *profile.channels])
_DEPTH_INDEX_NAMES = {"DMEA", "DBTM", "DVER", "DBTV", "DEPTH", "MD"}


def index_mnemonic_for(kind: str, current: str) -> str:
    """Mnemónico del índice al cambiar de tipo: el de omisión si el actual era otro de omisión o vacío."""
    current = current.strip()
    if not current or current.upper() in {m.upper() for m in DEFAULT_INDEX_MNEMONIC.values()}:
        return DEFAULT_INDEX_MNEMONIC[kind]
    return current


def is_wits_null(text: Optional[str]) -> bool:
    """El valor nulo de WITS (-999.25), escrito como sea."""
    try:
        return abs(float(text) - WITS_NULL) < 1e-9
    except (TypeError, ValueError):
        return False


def _fmt(value: float) -> str:
    return format(value, ".12g")


def index_key(index: str, time_index: bool):
    """Clave para ordenar un índice (fecha o profundidad), o None si no es de esa clase.

    Una cola o un log pueden traer índices de la otra clase (el perfil pasó de tiempo a profundidad):
    no se comparan entre sí, y nunca deben tumbar la transmisión.
    """
    try:
        if time_index:
            value = datetime.fromisoformat(str(index).strip().replace("Z", "+00:00"))
            return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        value = float(index)
        return None if math.isnan(value) or math.isinf(value) else value
    except (TypeError, ValueError):
        return None


def _after(key, last) -> bool:
    """Se conserva la fila: va después de `last`, o es de otra clase de índice (no se compara)."""
    return key is None or key > last


def iso_utc(value: datetime) -> str:
    value = value.astimezone(timezone.utc)
    return value.strftime("%Y-%m-%dT%H:%M:%S.") + f"{value.microsecond // 1000:03d}Z"


def _local_offset_minutes() -> int:
    offset = datetime.now().astimezone().utcoffset()
    return int(offset.total_seconds() // 60) if offset else 0


def _time_index(profile: MappingProfile, frame: Dict[str, str], now_utc: datetime,
                utc_offset_minutes: Optional[int]) -> Optional[str]:
    if profile.time_source == TimeSource.CLOCK:
        return iso_utc(now_utc)
    if profile.time_source == TimeSource.EPOCH_CODE:
        seconds = _number(frame.get(profile.index_code, ""))
        if seconds is None or seconds < 0:  # Windows no acepta fechas antes de 1970
            return None
        try:
            return iso_utc(datetime.fromtimestamp(seconds, tz=timezone.utc))
        except (OverflowError, OSError, ValueError):  # época fuera de rango: trama sin índice
            return None
    date, clock = frame.get(profile.date_code, ""), frame.get(profile.index_code, "")
    try:
        local = datetime.strptime(f"{date.split('.')[0].zfill(6)}{clock.split('.')[0].zfill(6)}", "%y%m%d%H%M%S")
    except ValueError:
        return None
    if profile.date_time_utc:
        return iso_utc(local.replace(tzinfo=timezone.utc))
    offset = _local_offset_minutes() if utc_offset_minutes is None else utc_offset_minutes
    return iso_utc((local - timedelta(minutes=offset)).replace(tzinfo=timezone.utc))


def build_row(profile: MappingProfile, frame: Dict[str, str], now_utc: datetime,
              utc_offset_minutes: Optional[int] = None,
              out_of_range: Optional[List[str]] = None) -> Optional[List[str]]:
    """
    Fila del log para una trama; None si la trama no trae un índice válido. Un valor fuera del rango
    válido de su canal va como nulo y su mnemónico se agrega a out_of_range.
    """
    if profile.is_time:
        index = _time_index(profile, frame, now_utc, utc_offset_minutes)
    else:
        depth = _number(frame.get(profile.index_code, ""))
        index = _fmt(depth) if depth is not None else None
    if index is None:
        return None
    row = [index]
    for c in profile.active():
        value = _number(frame.get(c.code, ""))
        sent = c.sent_value(value) if value is not None else None
        if sent is not None and not c.in_range(sent):
            if out_of_range is not None:
                out_of_range.append(c.mnemonic)
            sent = None
        row.append(_fmt(sent) if sent is not None else "")
    return row


# ---- unidades propias de un destino ----------------------------------------------

def for_destination(profile: MappingProfile, units: Dict[str, str]) -> MappingProfile:
    """
    Copia del perfil para un destino que registra algunas curvas en otra unidad compatible ({mnemónico:
    unidad}). Cada curva se convierte después de la regla del perfil: convertir(llega en → se envía en) +
    offset, y el resultado a la unidad del destino. Con conversiones afines eso es una sola conversión
    desde la unidad de llegada, con el offset escalado.
    """
    if not units:
        return profile
    channels = []
    for c in profile.channels:
        target = units.get(c.mnemonic, "")
        pair = conversion(c.unit, target) if target and target != c.unit else None
        if pair is None:
            channels.append(c)
            continue
        channels.append(replace(c, unit=target, source_unit=c.source_unit or c.unit, offset=c.offset * pair[0]))
    return replace(profile, channels=channels)


def convert_rows(rows: Sequence[Sequence[str]], mnemonics: Sequence[str],
                 changes: Dict[str, Tuple[str, str]]) -> List[List[str]]:
    """Filas ya armadas con algunas columnas pasadas de una unidad a otra ({mnemónico: (de, a)})."""
    cols = {i: changes[m] for i, m in enumerate(mnemonics) if m in changes}
    out = []
    for row in rows:
        new = list(row)
        for i, (src, dst) in cols.items():
            value = wits_value(new[i]) if i < len(new) else None
            if value is not None:
                converted = convert(value, src, dst)
                new[i] = _fmt(converted) if converted is not None else ""
        out.append(new)
    return out


# ---- lotes --------------------------------------------------------------------

class RowBatcher:
    """
    Acumula filas con índice estrictamente creciente. Una fila que no avanza se
    descarta y se cuenta: el DataStore rechaza datos fuera de orden (-1056).
    """

    taken_header = None  # la cola en disco (SpoolBuffer) informa aquí las curvas del lote tomado

    def __init__(self, time_index: bool, last_index: str = "") -> None:
        self._time = time_index
        self._rows: List[List[str]] = []
        self._last = self._key(last_index) if last_index else None
        self.rejected = 0

    def _key(self, index: str):
        return index_key(index, self._time)

    @property
    def pending(self) -> int:
        return len(self._rows)

    def add(self, row: Sequence[str]) -> bool:
        key = self._key(row[0])
        if key is None or (self._last is not None and key <= self._last):
            self.rejected += 1
            return False
        self._last = key
        self._rows.append(list(row))
        return True

    def take(self, max_nodes: int, max_points: int, width: int) -> List[List[str]]:
        limit = min(max_nodes or len(self._rows), max(1, (max_points or 10**12) // max(1, width)))
        batch, self._rows = self._rows[:limit], self._rows[limit:]
        return batch

    def ack(self) -> None:
        """En memoria el lote ya salió al tomarlo; nada que confirmar."""

    def commit(self) -> int:
        return 0

    def requeue(self, batch: List[List[str]]) -> None:
        """Devuelve al frente un lote que no se pudo enviar."""
        self._rows = [*batch, *self._rows]

    def drop_oldest(self, n: int) -> int:
        dropped = min(n, len(self._rows))
        del self._rows[:dropped]
        return dropped

    def resume_after(self, last_index: str) -> int:
        """El log ya tiene datos hasta last_index: descarta lo que no lo supera. Devuelve cuántas."""
        last = self._key(last_index)
        if last is None:  # el log trae otra clase de índice: lo valida prepare(), aquí no se descarta nada
            return 0
        before = len(self._rows)
        self._rows = [r for r in self._rows if _after(self._key(r[0]), last)]
        if not self._rows:
            self._last = last if self._last is None or last > self._last else self._last
        self.rejected += before - len(self._rows)
        return before - len(self._rows)


# Magnitudes que en perforación no son negativas: las plantillas proponen mínimo 0 (rango válido sugerido;
# se puede quitar por canal). Presión, caudal, peso (masa), torque, rotación y emboladas.
NON_NEGATIVE_QUANTITIES = {"force per area", "volume flow rate", "mass", "moment of force", "angle per time",
                           "per time", "force"}


def suggested_min(unit: str) -> Optional[float]:
    return 0.0 if units.quantity(unit) in NON_NEGATIVE_QUANTITIES else None


def profile_from_service(service: str, index_code: str) -> MappingProfile:
    """Perfil a partir de una plantilla de servicio; el código índice define la curva índice."""
    items = SERVICE_PROFILES[service]
    index = next((i for i in items if i[0] == index_code), None)
    if index is None:
        raise ValueError(f"El servicio {service} no tiene el código {index_code}.")
    # El tipo lo decide la unidad: la lista heredada de códigos de tiempo tiene errores (1719 es densidad).
    is_time = units.quantity(index[2]) == "time" or index[1].upper().startswith("TIME")
    channels = [ChannelMapping(c, m, u, description=d, valid_min=suggested_min(u))
                for c, m, u, d in items if c != index_code]
    return MappingProfile(
        name=service, index_kind="time" if is_time else "depth", index_code=index_code,
        index_mnemonic=index[1], index_unit="" if is_time else index[2], channels=channels,
        time_source=TimeSource.EPOCH_CODE if is_time else TimeSource.CLOCK)


@dataclass(frozen=True)
class ClockCheck:
    frame_time: str
    skew_seconds: int  # hora de la trama menos hora de recepción

    @property
    def looks_like_zone_offset(self) -> bool:
        """Diferencia de 1 a 14 horas casi exactas: la trama usa otra zona horaria."""
        hours, rest = divmod(abs(self.skew_seconds), 3600)
        return 1 <= hours <= 14 and min(rest, 3600 - rest) <= 120


def clock_check(profile: MappingProfile, frame: Dict[str, str], now_utc: datetime) -> Optional[ClockCheck]:
    """Compara la hora que trae la trama con el reloj del equipo (solo si el índice viene de la trama)."""
    if not profile.is_time or profile.time_source == TimeSource.CLOCK:
        return None
    index = _time_index(profile, frame, now_utc, None)
    if index is None:
        return None
    frame_dt = datetime.fromisoformat(index.replace("Z", "+00:00"))
    return ClockCheck(index, int(round((frame_dt - now_utc).total_seconds())))
