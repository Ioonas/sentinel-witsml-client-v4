"""
ui/styles/icons.py
Registro semántico de iconos para Sentinel-WITSML Client utilizando identificadores QtAwesome.
"""
from enum import Enum


class AppIcon(str, Enum):
    # Navegación y Shell
    NAV_CONNECTIONS = "fa5s.network-wired"
    NAV_MAPPINGS = "fa5s.project-diagram"
    NAV_WITSML = "fa5s.satellite-dish"
    NAV_SYSTEM_INFO = "fa5s.info-circle"
    NAV_TRAJECTORY = "fa5s.route"
    NAV_METRICS = "fa5s.chart-line"
    NAV_HEALTH = "fa5s.heartbeat"
    HELP = "fa5s.question-circle"
    INFO = "fa5s.info-circle"
    SYSTEM = "fa5s.desktop"
    LICENSE = "fa5s.certificate"
    HARDWARE = "fa5s.microchip"

    # Acciones CRUD y Archivos
    ACTION_ADD = "fa5s.plus"
    ACTION_DELETE = "fa5s.trash-alt"
    ACTION_SAVE = "fa5s.save"
    ACTION_SEARCH = "fa5s.search"
    ACTION_REFRESH = "fa5s.sync-alt"
    ACTION_DUPLICATE = "fa5s.clone"
    ACTION_WIZARD = "fa5s.magic"
    ACTION_IMPORT = "fa5s.file-import"
    ACTION_EXPORT = "fa5s.file-export"
    FOLDER_OPEN = "fa5s.folder-open"
    CATALOG = "fa5s.book"
    FILE_EXCEL = "fa5s.file-excel"
    FILE_XML = "fa5s.file-code"
    TABLE = "fa5s.table"
    UPLOAD = "fa5s.upload"

    # Herramientas y Configuración
    TOOLS_MENU = "fa5s.tools"
    SETTINGS = "fa5s.cog"
    LOCK_LOCKED = "fa5s.lock"
    LOCK_UNLOCKED = "fa5s.unlock"

    # Indicadores HMI, Telemetría y Roles
    INDEX_DEPTH = "fa5s.bullseye"
    INDEX_TIME = "fa5s.stopwatch"
    INDEX_FILTER = "fa5s.crosshairs"            # Asignación y filtrado de índices
    REROUTED_CHANNEL = "fa5s.random"             # Canal físico re-enrutado
    LIVE_TELEMETRY = "fa5s.circle"               # Presencia en búfer
    SIGNAL_STREAM = "fa5s.broadcast-tower"       # Transmisión activa de telemetría
    CHANNEL_STANDARD = "fa5s.hashtag"           # Canal estándar sin señal activa
    SERVER_ACTIVE = "fa5s.server"
    EVENT_CONSOLE = "fa5s.terminal"

    # Estados Operativos
    TRANSMIT_START = "fa5s.play"
    TRANSMIT_STOP = "fa5s.stop"
    STATE_WARNING = "fa5s.exclamation-triangle"
    STATE_ERROR = "fa5s.times-circle"
    STATE_SUCCESS = "fa5s.check-circle"
    STATUS_OK = "fa5s.check-circle"

    # Selección y Navegación
    SELECT_ALL = "fa5s.check-square"
    DESELECT_ALL = "fa5.square"
    CHECK = "fa5s.check"
    ARROW_LEFT = "fa5s.arrow-left"
    ARROW_RIGHT = "fa5s.arrow-right"