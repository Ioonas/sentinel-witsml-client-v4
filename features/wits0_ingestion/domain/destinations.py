"""
Destinos de una fuente WITS0 y política de reintentos. Dominio puro.

Un destino es un log de un servidor WMLS. Una fuente puede tener varios; cada uno
envía por su cuenta. La política sigue la especificación del DataStore (§8.1):
5 fallos de autenticación seguidos bloquean la cuenta 15 minutos y más de 20
intentos por minuto y por IP devuelven 429, así que una credencial rechazada no se
reintenta sola y la saturación respeta Retry-After.
"""
from dataclasses import dataclass, field
from typing import Dict, List, Optional
from urllib.parse import urlparse

from features.channel_mapping.domain.conversion import can_convert
from features.channel_mapping.domain.mapping import MappingProfile

MIN_WAIT_S, MAX_WAIT_S = 2, 60


@dataclass
class Destination:
    name: str
    use_panel_connection: bool = True   # usa la conexión abierta en el panel Servidor WMLS
    url: str = ""
    user: str = ""
    well: str = ""
    wellbore: str = ""
    log: str = ""
    log_name: str = ""
    channels: List[str] = field(default_factory=list)  # vacía: todos los del perfil
    depth_offset: float = 0.0
    enabled: bool = True
    server: str = ""  # nombre en el catálogo de servidores; vacío con use_panel_connection: el panel
    # Curvas que este destino registra en otra unidad compatible ({mnemónico: unidad}); el resto, la del perfil.
    units: Dict[str, str] = field(default_factory=dict)
    # Log de profundidad: lo que no avanza (repaso) o llega sin profundidad va a «<log>-repaso», por tiempo.
    review_log: bool = True

    @property
    def review_uid(self) -> str:
        return f"{self.log}-repaso"

    def server_label(self) -> str:
        if self.use_panel_connection:
            return "Conexión del panel Servidor WMLS"
        return f"{self.user} @ {urlparse(self.url).hostname or self.url}"

    @property
    def secret_key(self) -> str:
        return f"{self.url}|{self.user}"

    def errors(self, profile: Optional[MappingProfile]) -> List[str]:
        errors = []
        if not self.name.strip():
            errors.append("El destino necesita un nombre.")
        if not self.use_panel_connection:
            if urlparse(self.url).scheme != "https" or not urlparse(self.url).hostname:
                errors.append("La URL del servidor debe empezar con https:// (el DataStore rechaza HTTP sin TLS).")
            if not self.user.strip():
                errors.append("Indica el usuario de la cuenta de servicio.")
        for label, value in (("pozo", self.well), ("wellbore", self.wellbore), ("log", self.log)):
            if not value.strip():
                errors.append(f"Indica el UID del {label} destino.")
        if profile is not None:
            known = {c.mnemonic for c in profile.channels}
            missing = [m for m in self.channels if m not in known]
            if missing:
                errors.append(f"El perfil «{profile.name}» no tiene los canales {', '.join(missing)}.")
            sent = {c.mnemonic: c.unit for c in profile.channels}
            for mnem, unit in sorted(self.units.items()):
                if mnem not in sent:
                    errors.append(f"Unidad propia de {mnem}: el perfil «{profile.name}» no tiene esa curva.")
                elif not can_convert(sent[mnem], unit):
                    errors.append(f"Unidad propia de {mnem}: {unit} no es la misma magnitud que {sent[mnem]}.")
            if self.depth_offset and profile.is_time:
                errors.append("El desplazamiento de profundidad solo aplica a logs de profundidad.")
        return errors


@dataclass
class ServerConfig:
    """Servidor del catálogo (Configuración › Servidores). La contraseña va en el SecretStore."""
    name: str
    url: str
    user: str

    @property
    def secret_key(self) -> str:
        return f"{self.url}|{self.user}"

    def label(self) -> str:
        return f"{self.name} · {self.user} @ {urlparse(self.url).hostname or self.url}"

    def server_label(self) -> str:  # misma interfaz que Destination (diálogo de contraseña)
        return f"{self.user} @ {urlparse(self.url).hostname or self.url}"

    def errors(self) -> List[str]:
        errors = []
        if not self.name.strip():
            errors.append("El servidor necesita un nombre.")
        if urlparse(self.url).scheme != "https" or not urlparse(self.url).hostname:
            errors.append("La URL debe empezar con https:// (el DataStore rechaza HTTP sin TLS).")
        if not self.user.strip():
            errors.append("Indica el usuario de la cuenta de servicio.")
        return errors


def effective_channels(source, dest: Destination, profile: MappingProfile) -> List[str]:
    """Canales que se envían a un destino (sin el índice), en el orden del perfil.

    Selección de la fuente si la tiene; si no, la de los canales habilitados del perfil. Un destino con lista
    propia la restringe: con fuente explícita, intersección; sin ella, la lista del destino define la selección.
    Un destino nunca amplía la selección de la fuente. Una lista de fuente sin ningún canal del perfil da vacío.
    """
    all_mnemonics = [c.mnemonic for c in profile.channels]
    src = set(getattr(source, "channels", []) or [])
    dst = set(dest.channels or [])
    if src and dst:
        base = src & dst
    elif src:
        base = src
    elif dst:
        base = dst
    else:
        base = {c.mnemonic for c in profile.channels if c.enabled}
    return [m for m in all_mnemonics if m in base]


@dataclass(frozen=True)
class Outcome:
    kind: str       # "auth" | "busy" | "network" | "data"
    wait_s: float   # 0 si no se reintenta solo
    message: str


class SendPolicy:
    """Clasifica un fallo de envío y decide la espera antes del siguiente intento."""

    def __init__(self) -> None:
        self._failures = 0

    def reset(self) -> None:
        self._failures = 0

    def _backoff(self) -> float:
        wait = min(MAX_WAIT_S, MIN_WAIT_S * 2 ** self._failures)
        self._failures += 1
        return wait

    def classify(self, exc: BaseException) -> Outcome:
        # Se reconoce por atributos para no depender de los adaptadores:
        # `status` (WmlsHttpError) y `code` negativo (WmlsError).
        status = getattr(exc, "status", None)
        if status in (401, 403):
            return Outcome("auth", 0, "El servidor rechazó la cuenta o la contraseña. "
                                      "No se reintenta para no bloquear la cuenta.")
        if status in (429, 503):
            wait = getattr(exc, "retry_after", None) or self._backoff()
            return Outcome("busy", wait, f"Servidor ocupado (HTTP {status}); se reintenta en {wait:g} s.")
        code = getattr(exc, "code", None)
        if isinstance(code, int) and code < 0:
            return Outcome("data", 0, f"El servidor rechazó el lote: {exc}")
        wait = self._backoff()
        detail = str(exc).strip() or type(exc).__name__
        return Outcome("network", wait, f"Sin respuesta: {detail} Se reintenta en {wait:g} s.")
