from typing import List, Tuple, Dict, Any, Optional
from features.channel_mapping.domain.catalogs import (
    DEFAULT_WITS0_CATALOG,
    WITSML_STANDARD_MNEMONICS,
    get_mnemonic_description,
    is_time_channel
)
from shared.domain.uom import validate_uom


SERVICE_PROFILE_TEMPLATES: Dict[str, List[Tuple[str, str, str, str]]] = {
    "Flex (Canales sin estándar)": [],
    "Cementación_RN": [
        ("1712", "CPPA", "Pa", "Presion de bombeo de cemento"),
        ("1716", "CFIA", "m3/min", "Gasto de flujo de cemento entrando"),
        ("1719", "CDIA", "g/cm3", "Densidad de lechada del cemento entrante"),
        ("1721", "ECDC", "g/cm3", "Densidad equivalente de circulacion en la zapata"),
        ("1728", "CIVL", "m3", "Volumen individual de cemento bombeado"),
        ("1730", "CTVL", "m3", "Volumen total de cemento bombeado"),
        ("1799", "TIME", "s", "Tiempo de Operación"),
    ],
    "Cromatografía_Depth": [
        ("1208", "DMEA12", "m", "Profundidad del retorno del gas (lag depth)"),
        ("1210", "DBTM12", "m", "Profundidad de la barrena (mdbmr)"),
        ("1212", "METH", "ppm", "Metano"),
        ("1213", "ETH", "ppm", "Etano"),
        ("1214", "PRP", "ppm", "Propano"),
        ("1215", "IBUT", "ppm", "Isobutano"),
        ("1216", "NBUT", "ppm", "N-butano"),
        ("1217", "IPEN", "ppm", "Isopentano"),
        ("1218", "NPEN", "ppm", "Nor-pentano"),
        ("1222", "CO2", "ppm", "Dioxido de Carbono"),
    ],
    "Cromatografía_Time": [
        ("1208", "DMEA12", "m", "Profundidad del retorno del gas (lag depth)"),
        ("1212", "METH", "ppm", "Metano"),
        ("1213", "ETH", "ppm", "Etano"),
        ("1214", "PRP", "ppm", "Propano"),
        ("1215", "IBUT", "ppm", "Isobutano"),
        ("1216", "NBUT", "ppm", "N-butano"),
        ("1217", "IPEN", "ppm", "Isopentano"),
        ("1218", "NPEN", "ppm", "Nor-pentano"),
        ("1219", "EPEN", "ppm", "Neo-pentano"),
        ("1220", "IHEX", "ppm", "Isohexano"),
        ("1221", "NHEX", "ppm", "N-hexano"),
        ("1222", "CO2", "ppm", "Dioxido de Carbono"),
        ("1299", "RIGTIME-12", "s", "RIGTIME-12"),
    ],
    "Depth_RN": [
        ("0110", "DMEA", "m", "Profundidad del Agujero desarrollada"),
        ("0111", "DVER", "m", "Profundidad del Agujero vertical"),
        ("0112", "BPOS", "m", "Posicion del Block"),
        ("0113", "ROPA", "min/m", "Ritmo de Penetracion (ROP)"),
        ("0114", "HKLA", "kg", "Carga del gancho"),
        ("0115", "ROP", "m/h", "ROP"),
        ("0116", "WOBA", "kg", "Peso sobre la barrena"),
        ("0118", "TQA", "N.m", "Torque"),
        ("0120", "RPMA", "rpm", "Velocidad de la Rotaria"),
        ("0121", "SPPA", "Pa", "Presion de bombeo"),
        ("0122", "CHKP", "Pa", "Presion Espacio Anular (TR)"),
        ("0123", "SPM1", "1/min", "Emboladas por minuto bomba 1"),
        ("0124", "SPM2", "1/min", "Emboladas por minuto bomba 2"),
        ("0125", "SPM3", "1/min", "Emboladas por minuto bomba 3"),
        ("0126", "TVA", "m3", "Volumen presas activo"),
        ("0127", "TVCA", "m3", "Volumen Ganado/Recuperado"),
        ("0128", "MFOP", "%", "Flujo salida"),
        ("0129", "MFOA", "m3/min", "Gasto a la salida"),
        ("0130", "MFIA", "m3/min", "Gasto de entrada"),
        ("0131", "MDOA", "g/cm3", "Densidad salida"),
        ("0132", "MDIA", "g/cm3", "Densidad entrada"),
        ("0133", "MTOA", "degC", "Temperatura salida"),
        ("0134", "MTIA", "degC", "Temperatura entrada"),
        ("0137", "STKC", "1/min", "Emboladas por minuto totales (EPMT)"),
        ("0140", "GASA", "ppm", "Unidades de Gas"),
        ("0141", "TRM", "min", "Tiempo de Atraso"),
        ("0142", "RPMC", "rpm", "RPM Totales de Fondo"),
        ("0143", "TRPM", "rpm", "Velocidad de la Rotaria Total"),
        ("0144", "RPMF", "rpm", "RPM del motor de fondo"),
        ("0190", "TQE", "A", "Torque Electrico"),
        ("0198", "TVT", "m3", "Volúmen de presas totales"),
    ],
    "Depth_Filtro": [
        ("0110", "DMEA", "m", "Profundidad del Agujero desarrollada"),
        ("0111", "DVER", "m", "Profundidad del Agujero vertical"),
        ("0112", "BPOS", "m", "Posicion del Block"),
        ("0113", "ROPA", "min/m", "Ritmo de Penetracion (ROP)"),
        ("0114", "HKLA", "kg", "Carga del gancho"),
        ("0115", "ROP", "m/h", "ROP"),
        ("0116", "WOBA", "kg", "Peso sobre la barrena"),
        ("0118", "TQA", "N.m", "Torque"),
        ("0120", "RPMA", "rpm", "Velocidad de la Rotaria"),
        ("0121", "SPPA", "Pa", "Presion de bombeo"),
        ("0122", "CHKP", "Pa", "Presion Espacio Anular (TR)"),
        ("0123", "SPM1", "1/min", "Emboladas por minuto bomba 1"),
        ("0124", "SPM2", "1/min", "Emboladas por minuto bomba 2"),
        ("0125", "SPM3", "1/min", "Emboladas por minuto bomba 3"),
        ("0126", "TVA", "m3", "Volumen presas activo"),
        ("0127", "TVCA", "m3", "Volumen Ganado/Recuperado"),
        ("0128", "MFOP", "%", "Flujo salida"),
        ("0129", "MFOA", "m3/min", "Gasto a la salida"),
        ("0130", "MFIA", "m3/min", "Gasto de entrada"),
        ("0131", "MDOA", "g/cm3", "Densidad salida"),
        ("0132", "MDIA", "g/cm3", "Densidad entrada"),
        ("0133", "MTOA", "degC", "Temperatura salida"),
        ("0134", "MTIA", "degC", "Temperatura entrada"),
        ("0137", "STKC", "1/min", "Emboladas por minuto totales (EPMT)"),
        ("0140", "GASA", "ppm", "Unidades de Gas"),
        ("0141", "TRM", "min", "Tiempo de Atraso"),
        ("0142", "RPMC", "rpm", "RPM Totales de Fondo"),
        ("0143", "TRPM", "rpm", "Velocidad de la Rotaria Total"),
        ("0144", "RPMF", "rpm", "RPM del motor de fondo"),
        ("0190", "TQE", "A", "Torque Electrico"),
        ("0198", "TVT", "m3", "Volúmen de presas totales"),
        ("1110", "TVT11", "m3", "Volúmen de presas totales 11"),
        ("1199", "DMEA11", "m", "Profundidad Medida 11"),
    ],
    "Drill_Doc_Depth_RN": [
        ("0108", "DMEA", "m", "Profundidad Agujero Desarrollada"),
        ("0138", "DCBA", "N.m", "Momento de Flexion"),
        ("0139", "DCTA", "N.m", "Torque Promedio"),
        ("0140", "DCTX", "N.m", "Torque Maximo"),
        ("0141", "DCWA", "kg", "PSB Promedio"),
        ("0142", "DCWX", "kg", "PSB Maximo"),
    ],
    "Drill_Doc_Time_RN": [
        ("0138", "DCBA", "N.m", "Momento de Flexion"),
        ("0139", "DCTA", "N.m", "Torque Promedio"),
        ("0140", "DCTX", "N.m", "Torque Maximo"),
        ("0141", "DCWA", "kg", "PSB Promedio"),
        ("0142", "DCWX", "kg", "PSB Maximo"),
        ("0199", "RIGTIME-10", "s", "RIGTIME-10"),
    ],
    "Hta_de_Fondo_RN": [
        ("0708", "DSVM", "m", "Profundidad Desarrollada del MWD"),
        ("0709", "DSVV", "m", "Profundidad Vertical del MWD"),
        ("0713", "SINC", "dega", "Angulo de Inclinacion"),
        ("0714", "SAZ", "dega", "Azimuth"),
        ("0715", "SAZC", "dega", "Azimuth (corregido)"),
        ("0716", "SMTF", "dega", "Orientacion Cara Herramienta/Toolface"),
        ("0717", "SGTF", "dega", "Gravedad cara herramienta/Gravity toolface"),
        ("0718", "SNS", "m", "Posicion Norte-Sur"),
        ("0719", "SEW", "m", "Posicion Este-Oeste"),
        ("0720", "SDLS", "dega/30m", "Severidad"),
        ("0722", "SVS", "m", "Seccion Vertical"),
        ("0808", "DMEA8", "m", "Profundidad Agujero Desarrollada"),
        ("0809", "DVER8", "m", "Profundidad Agujero Vertical"),
        ("0813", "DR1M", "m", "Profundidad sensor (Somera)"),
        ("0814", "DR1V", "m", "Profundidad Vertical sensor (Somera)"),
        ("0815", "MR1", "ohm.m", "Resistividad Somera"),
        ("0817", "DR2M", "m", "Profundidad sensor (Profunda)"),
        ("0818", "DR2V", "m", "Profundidad Vertical sensor (Profunda)"),
        ("0819", "MR2", "ohm.m", "Resistividad Profunda"),
        ("0821", "DG1M", "m", "Profundidad Sensor (Rayos Gamma)"),
        ("0822", "DG1V", "m", "Profundidad vertical Sensor (Rayos Gamma)"),
        ("0823", "MG1", "gAPI", "Rayos Gamma"),
        ("0829", "DP1M", "m", "Profundidad Sensor (Porosidad Neutron)"),
        ("0830", "DP1V", "m", "Profundidad vertical Sensor (Porosidad Neutron)"),
        ("0831", "MPO1", "%", "Porosidad neutron"),
        ("0839", "DFDM", "m", "Profundidad Sensor (RHOB)"),
        ("0840", "DFDV", "m", "Profundidad vertical Sensor (RHOB)"),
        ("0841", "MFD", "g/cm3", "Densidad (RHOB)"),
        ("0842", "DCLM", "m", "Profundidad Sensor (Diametro agujero)"),
        ("0843", "DCLV", "m", "Profundidad vertical Sensor (Diametro agujero)"),
    ],
    "MPD_RN": [
        ("0199", "TIME", "date time", "Tiempo de Registro"),
        ("0156", "PLP", "Pa", "Presion linea primaria"),
        ("0157", "GSS", "m3/min", "Gas de salida separador"),
        ("0158", "IG1", "m3/min", "Inyeccion de gas 1"),
        ("0159", "IG2", "m3/min", "Inyeccion de gas 2"),
        ("0160", "IG3", "m3/min", "Inyeccion de gas 3"),
        ("0161", "PS", "Pa", "Presión de Separador"),
        ("0162", "PA", "Pa", "Presión de Anular"),
        ("0163", "PLS", "Pa", "Presión de Linea de Secundaria"),
        ("0164", "TLP", "degC", "Temperatura de Linea Primaria"),
        ("0165", "TLS", "degC", "Temperatura de Linea Secundaria"),
        ("0167", "FIN", "m3/min", "Flujo de Entrada Coriolis"),
        ("0168", "FSC", "m3/min", "Flujo de Salida Coriolis"),
        ("0169", "TSC", "degC", "Temperatura Coriolis"),
        ("0170", "APE_CHO_A", "%", "Apertura de Choke A"),
        ("0171", "APE_CHO_B", "%", "Apertura de Choke B"),
        ("0172", "PDIG", "Pa", "Presión Diferencial de Inyección de Gas"),
        ("0173", "TIG", "degC", "Temperatura de Inyección de Gas"),
        ("0174", "PMXGS", "Pa", "Presión Máxima de Gas de Salida"),
        ("0175", "PMXIG", "Pa", "Presión Máxima de Inyección de Gas"),
        ("0176", "PDGS", "Pa", "Presión Máxima de Inyección de Gas"),
        ("0177", "TGS", "degC", "Temperatura de Gas de Salida"),
        ("0178", "DEC", "g/cm3", "Densidad Equivalente de Circulación"),
        ("0179", "CLI", "Pa", "Controladora de Líquidos"),
        ("0181", "VGDLDS", "m3", "Volumen Ganado Liquidos Despues Separador"),
    ],
    "PWD_Time_RN": [
        ("0913", "MBPA", "Pa", "Presion Anular"),
        ("0914", "MBPI", "Pa", "Presion Interna"),
        ("0928", "TEMP", "degC", "Temperatura"),
        ("0926", "ECD", "g/cm3", "ECD"),
        ("0999", "RIGTIME-09", "s", "RIGTIME-09"),
    ],
    "Time_RN": [
        ("0107", "ACTC", "unitless", "Codigo de Actividad"),
        ("0108", "DBTM", "m", "Profundidad de la barrena (mdbmr)"),
        ("0110", "DMEA", "m", "Profundidad desarrollada (mdbmr)"),
        ("0111", "DVER", "m", "Profundidad vertical (mvbmr)"),
        ("0112", "BPOS", "m", "Posicion del Block"),
        ("0113", "ROPA", "min/m", "Ritmo de penetracion (ROP)"),
        ("0114", "HKLA", "kg", "Carga del gancho"),
        ("0115", "ROP", "m/h", "ROP"),
        ("0116", "WOBA", "kg", "Peso sobre la barrena"),
        ("0118", "TQA", "N.m", "Torque"),
        ("0120", "RPMA", "rpm", "Velocidad de la Rotaria"),
        ("0121", "SPPA", "Pa", "Presion de Bombeo"),
        ("0122", "CHKP", "Pa", "Presion espacio anular (TR)"),
        ("0123", "SPM1", "1/min", "Emboladas por minuto bomba 1"),
        ("0124", "SPM2", "1/min", "Emboladas por minuto bomba 2"),
        ("0125", "SPM3", "1/min", "Emboladas por minuto bomba 3"),
        ("0127", "TVCA", "m3", "Volumen ganado/recuperado"),
        ("0128", "MFOP", "%", "Flujo de salida"),
        ("0129", "MFOA", "m3/min", "Gasto a la salida"),
        ("0130", "MFIA", "m3/min", "Gasto (de entrada)"),
        ("0131", "MDOA", "g/cm3", "Densidad Salida"),
        ("0132", "MDIA", "g/cm3", "Densidad Entrada"),
        ("0133", "MTOA", "degC", "Temperatura Salida"),
        ("0134", "MTIA", "degC", "Temperatura Entrada"),
        ("0137", "STKC", "1/min", "Emboladas por minuto totales"),
        ("0139", "DRTM", "m", "Profundidad de atraso"),
        ("0140", "GASA", "ppm", "Unidades de Gas"),
        ("0141", "TRM", "min", "Tiempo de atraso"),
        ("0142", "RPMC", "rpm", "RPM Totales de fondo"),
        ("0143", "TRPM", "rpm", "Velocidad de la Rotaria total"),
        ("0144", "RPMF", "rpm", "RPM del motor de fondo"),
        ("0149", "STKA", "Euc", "Emboladas acumuladas"),
        ("0190", "TQE", "A", "Torque Electrico"),
        ("0199", "TIME", "s", "TIME"),
        ("1110", "TVT", "m3", "Volumen de presas totales"),
        ("1115", "TV01", "m3", "Volumen de presas de asentamiento"),
        ("1116", "TV02", "m3", "Volumen de presa de mezclado"),
        ("1117", "TV03", "m3", "Volumen de presa de succion"),
        ("1118", "TV04", "m3", "Volumen de presa ecologica"),
        ("1119", "TV05", "m3", "Volumen de presa de baches"),
        ("1120", "TV06", "m3", "Volumen de presa auxiliar 01"),
        ("1121", "TV07", "m3", "Volumen de presa auxiliar 02"),
        ("1122", "TV08", "m3", "Volumen de presa auxiliar 03"),
        ("1123", "TV09", "m3", "Volumen de presa auxiliar 04"),
        ("1124", "TV10", "m3", "Volumen de presa auxiliar 05"),
        ("1125", "TV11", "m3", "Volumen de presa auxiliar 06"),
        ("1129", "TTV1", "m3", "Tanque de Viajes"),
        ("1199", "RIGTIME-11", "s", "RIGTIME-11"),
    ],
}

PROFILE_PREVIEWS: Dict[str, str] = {
    "Flex (Canales sin estándar)": "Sin canales predefinidos. Los canales se agregarán manualmente o vía streaming.",
    "Cementación_RN": "7 Canales base: CPPA, CFIA, CDIA, ECDC, CIVL, CTVL, TIME.",
    "Cromatografía_Depth": "10 Canales base: DMEA12, DBTM12, METH, ETH, PRP, IBUT, NBUT, IPEN, NPEN, CO2.",
    "Cromatografía_Time": "13 Canales base: DMEA12, gases C1-C6, CO2, RIGTIME-12.",
    "Depth_RN": "31 Canales base de perforación en función de la profundidad (DMEA).",
    "Depth_Filtro": "33 Canales filtrados con extensiones de prof. secundaria (DMEA11).",
    "Drill_Doc_Depth_RN": "6 Canales de herramientas de fondo (BHA) por profundidad.",
    "Drill_Doc_Time_RN": "6 Canales de herramientas de fondo (BHA) por tiempo (RIGTIME-10).",
    "Hta_de_Fondo_RN": "30 Canales de herramientas de fondo MWD/LWD y registros físicos (DSVM, MR1, MG1, MFD...).",
    "MPD_RN": "25 Canales de perforación con presión controlada (MPD).",
    "PWD_Time_RN": "5 Canales de presión y temperatura mientras se perfora por tiempo (MBPA, MBPI, TEMP, ECD).",
    "Time_RN": "48 Canales de adquisición en base de tiempo general, incluyendo presas y tanques de lodo detallados.",
}

def list_available_profiles() -> List[str]:
    return list(SERVICE_PROFILE_TEMPLATES.keys())

def get_service_profile_channels(profile_name: str) -> List[Tuple[str, str, str, str]]:
    return SERVICE_PROFILE_TEMPLATES.get(profile_name, [])

def get_profile_preview(profile_name: str) -> str:
    return PROFILE_PREVIEWS.get(profile_name, "")


# -------------------------------------------------------------------------
# Utilidades de metadatos y normalización (Requeridas por Asistentes y Vistas)
# -------------------------------------------------------------------------
def normalize_routing_code(code: Any) -> str:
    """Normaliza un código de canal numérico a 4 dígitos limpios."""
    if code is None:
        return ""
    digits = "".join(ch for ch in str(code).replace(".", "").strip() if ch.isdigit())
    return digits.zfill(4) if digits else ""


class WitsMetadataResult(tuple):
    """Objeto polimórfico compatible con desempaquetado de tupla (mnem, uom, desc, index_role) y diccionario."""
    def __new__(cls, mnemonic: str, uom: str, description: str, index_role: str):
        return super().__new__(cls, (mnemonic, uom, description, index_role))

    @property
    def witsml(self) -> str:
        return self[0]

    @property
    def mnemonic(self) -> str:
        return self[0]

    @property
    def uom(self) -> str:
        return self[1]

    @property
    def desc(self) -> str:
        return self[2]

    @property
    def description(self) -> str:
        return self[2]

    @property
    def index(self) -> str:
        return self[3]

    @property
    def index_role(self) -> str:
        return self[3]

    def __getitem__(self, item):
        if isinstance(item, str):
            mapping = {
                'witsml': self[0], 'mnemonic': self[0], 'witsml_channel': self[0],
                'uom': self[1], 'unit': self[1],
                'desc': self[2], 'description': self[2],
                'index': self[3], 'index_role': self[3]
            }
            if item in mapping:
                return mapping[item]
            raise KeyError(item)
        return super().__getitem__(item)

    def get(self, item: str, default=None):
        try:
            return self[item]
        except KeyError:
            return default


def resolve_wits_metadata(code: str) -> WitsMetadataResult:
    """Determina mnemónico WITSML, UOM estándar, descripción y rol de índice para un código WITS0."""
    clean_code = normalize_routing_code(code)

    if clean_code in DEFAULT_WITS0_CATALOG:
        mnem, raw_uom = DEFAULT_WITS0_CATALOG[clean_code]
    else:
        mnem = f"WITS_{clean_code}"
        raw_uom = "unitless"

    _, valid_uom = validate_uom(raw_uom)
    desc = get_mnemonic_description(mnem)
    if desc == "Mnemónico personalizado":
        desc = f"Canal WITS {clean_code}"

    if clean_code in ("0108", "0110", "0111") or mnem in ("DMEA", "DBTM", "DVER", "DEPTH"):
        idx_role = "depth"
    elif is_time_channel(clean_code, mnem, valid_uom):
        idx_role = "time"
    else:
        idx_role = "none"

    return WitsMetadataResult(mnem, valid_uom, desc, idx_role)