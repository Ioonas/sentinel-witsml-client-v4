from typing import Tuple, Dict
from shared.domain.uom import WITSML_UOMS

FORBIDDEN_MNEMONIC_CHARS = ["'", '"', "<", ">", "/", "\\", "&", ",", " "]

WITS0_TIME_CHANNELS = {
    "0119", "0141", "0199", "0238", "0738", "1119", "1219", "1719", "1899"
}

DEFAULT_WITS0_CATALOG: Dict[str, Tuple[str, str]] = {
    "0108": ("DBTM", "m"), "0109": ("DMCK", "m"), "0110": ("DMEA", "m"),
    "0111": ("DVER", "m"), "0112": ("BPOS", "m"), "0113": ("ROPA", "m/h"),
    "0114": ("HKLA", "ton"), "0115": ("HKLX", "ton"), "0116": ("WOBA", "ton"),
    "0117": ("WOBX", "ton"), "0118": ("TQA", "kN.m"), "0119": ("TIME", "s"),
    "0120": ("RPMA", "rpm"), "0121": ("SPPA", "kPa"), "0122": ("CHKP", "kPa"),
    "0123": ("SPM1", "1/min"), "0124": ("SPM2", "1/min"), "0125": ("SPM3", "1/min"),
    "0127": ("TVCA", "m3"), "0128": ("MFOP", "%"), "0129": ("MFOA", "L/min"),
    "0130": ("MFIA", "L/min"), "0131": ("MDOA", "g/cm3"), "0132": ("MDIA", "g/cm3"),
    "0133": ("MTOA", "degC"), "0134": ("MTIA", "degC"), "0137": ("STKC", "1/min"),
    "0138": ("DCBA", "N.m"), "0139": ("DCTA", "N.m"), "0140": ("DCTX", "N.m"),
    "0141": ("DCWA", "kg"), "0142": ("DCWX", "kg"), "0143": ("TRPM", "rpm"),
    "0144": ("RPMF", "rpm"), "0156": ("PLP", "Pa"), "0157": ("GSS", "m3/min"),
    "0158": ("IG1", "m3/min"), "0159": ("IG2", "m3/min"), "0160": ("IG3", "m3/min"),
    "0161": ("PS", "Pa"), "0162": ("PA", "Pa"), "0163": ("PLS", "Pa"),
    "0164": ("TLP", "degC"), "0165": ("TLS", "degC"), "0166": ("DSC", "g/cm3"),
    "0167": ("FIN", "m3/min"), "0168": ("FSC", "m3/min"), "0169": ("TSC", "degC"),
    "0170": ("APE_CHO_A", "%"), "0171": ("APE_CHO_B", "%"), "0172": ("PDIG", "Pa"),
    "0173": ("TIG", "degC"), "0174": ("PMXGS", "Pa"), "0175": ("PMXIG", "Pa"),
    "0176": ("PDGS", "Pa"), "0177": ("TGS", "degC"), "0178": ("DEC", "g/cm3"),
    "0179": ("CLI", "Pa"), "0181": ("VGDLDS", "m3"), "0199": ("TIME", "s"),
    "0208": ("SPM1", "1/min"), "0209": ("SPM2", "1/min"), "0210": ("SPM3", "1/min"),
    "0214": ("STK_TOTAL", "unitless"), "0508": ("VOL_PIT_ACT", "m3"),
    "0509": ("VOL_PIT_TOT", "m3"), "0510": ("GAIN_LOSS", "m3"),
    "1110": ("TVT", "m3"), "1115": ("TV01", "m3"), "1116": ("TV02", "m3"),
    "1117": ("TV03", "m3"), "1118": ("TV04", "m3"), "1119": ("TV05", "m3"),
    "1120": ("TV06", "m3"), "1121": ("TV07", "m3"), "1129": ("TTV1", "m3"),
    "0708": ("DSVM", "m"), "0709": ("DSVV", "m"), "0713": ("SINC", "deg"),
    "0715": ("SAZC", "deg"), "0716": ("SMTF", "deg"), "0717": ("SGTF", "deg"),
    "0718": ("SNS", "m"), "0719": ("SEW", "m"), "0720": ("SOLS", "deg/30m"),
    "0722": ("SVS", "m"), "0815": ("MR1", "ohm.m"), "0819": ("MR2", "ohm.m"),
    "0823": ("MG1", "gAPI"), "0831": ("MPO1", "%"), "0841": ("MFD", "g/cm3"),
    "0844": ("MCLP", "mm"), "0852": ("VAXIAL", "m/s2"), "0853": ("VLAT", "m/s2"),
    "0854": ("MSR1", "us/m"), "0913": ("MBPA", "kPa"), "0914": ("MBP", "kPa"),
    "0926": ("ECD", "g/cm3"), "0928": ("TEMP", "degC"), "1212": ("METH", "ppm"),
    "1213": ("ETH", "ppm"), "1214": ("PRP", "ppm"), "1215": ("IBUT", "ppm"),
    "1216": ("NBUT", "ppm"), "1217": ("IPEN", "ppm"), "1218": ("NPEN", "ppm"),
    "1222": ("CO2", "ppm"), "1250": ("H2S1", "ppm"), "1251": ("H2S2", "ppm"),
    "1252": ("H2S3", "ppm"), "1253": ("H2S4", "ppm"), "1712": ("CPPA", "Pa"),
    "1716": ("CFIA", "L/min"), "1719": ("CDIA", "g/cm3"), "1721": ("ECDC", "g/cm3"),
    "1728": ("CIVL", "m3"), "1730": ("CTVL", "m3"), "0950": ("ROP", "m/h"),
    "1050": ("RPM", "rpm"), "1051": ("DBTM", "m"), "1052": ("WOB", "klbf"),
    "1055": ("DMEA", "m"), "1812": ("SPPA", "kPa"), "1813": ("CHKP", "kPa"),
    "1815": ("FLOWIN", "L/min"), "1821": ("GAS_TOTAL", "%"), "1899": ("TIME", "s")
}

WITSML_STANDARD_MNEMONICS: Dict[str, str] = {
    "ACTC": "Código de Actividad", "DBTM": "Profundidad de la barrena (mdbmr)",
    "DMEA": "Profundidad desarrollada del agujero (mdbmr)", "DVER": "Profundidad vertical del agujero (mvbmr)",
    "BPOS": "Posición del Block", "ROPA": "Ritmo de penetración inverso (ROP)",
    "HKLA": "Carga del gancho", "ROP": "Velocidad de Penetración",
    "WOBA": "Peso sobre la barrena", "WOB": "Peso sobre Barrena",
    "TQA": "Torque", "TORQ": "Torque", "RPMA": "Velocidad de la Rotaria",
    "RPM": "Revoluciones por Minuto", "SPPA": "Presión de Bombeo / Tubo Vertical",
    "CHKP": "Presión en Línea de Ahogo", "SPM1": "Emboladas por minuto bomba 1",
    "SPM2": "Emboladas por minuto bomba 2", "SPM3": "Emboladas por minuto bomba 3",
    "STKC": "Emboladas por minuto totales (EPMT)", "STKA": "Emboladas acumuladas",
    "TQE": "Torque Eléctrico", "TIME": "Tiempo de Registro / Operación",
    "TVA": "Volumen presas activo", "TVCA": "Volumen Ganado / Recuperado",
    "MFOP": "% Flujo de salida", "MFOA": "Gasto a la salida",
    "MFIA": "Gasto de entrada", "MDOA": "Densidad salida",
    "MDIA": "Densidad entrada", "MTOA": "Temperatura salida",
    "MTIA": "Temperatura entrada", "MWIN": "Densidad de Lodo Entrada",
    "MWOUT": "Densidad de Lodo Salida", "TEMPIN": "Temperatura Lodo Entrada",
    "TEMPOUT": "Temperatura Lodo Salida", "GAS_TOTAL": "Gas Total de Superficie",
    "TVT": "Volumen de presas totales", "TV01": "Presa de asentamiento",
    "TV02": "Presa de mezclado", "TV03": "Presa de succión",
    "TV04": "Presa ecológica", "TV05": "Presa de baches",
    "TV06": "Presa auxiliar 01", "TV07": "Presa auxiliar 02",
    "TV08": "Presa auxiliar 03", "TV09": "Presa auxiliar 04",
    "TV10": "Presa auxiliar 05", "TV11": "Presa auxiliar 06",
    "TTV1": "Tanque de Viajes", "CPPA": "Presión de bombeo de cemento",
    "CFIA": "Gasto de flujo de cemento entrando", "CDIA": "Densidad de lechada del cemento",
    "ECDC": "Densidad equivalente de circulación en zapata", "CIVL": "Volumen individual de cemento",
    "CTVL": "Volumen total de cemento bombeado", "DMEA12": "Profundidad retorno gas (lag depth)",
    "DBTM12": "Profundidad de la barrena para gas", "METH": "Metano (C1)",
    "ETH": "Etano (C2)", "PRP": "Propano (C3)", "IBUT": "Isobutano (iC4)",
    "NBUT": "N-butano (nC4)", "IPEN": "Isopentano (iC5)", "NPEN": "Nor-pentano (nC5)",
    "EPEN": "Neo-pentano", "IHEX": "Isohexano", "NHEX": "N-hexano",
    "CO2": "Dióxido de Carbono", "GASA": "Unidades de Gas", "TRM": "Tiempo de Atraso",
    "DRTM": "Profundidad de atraso", "INCL": "Inclinación", "AZIM": "Azimut",
    "TF_M": "Toolface Magnético", "TF_G": "Toolface Gravedad", "GR": "Rayos Gamma MWD",
    "RES_DEP": "Resistividad Profunda", "DSVM": "Profundidad Desarrollada MWD",
    "DSVV": "Profundidad Vertical MWD", "SINC": "Ángulo de Inclinación MWD",
    "SAZ": "Azimuth MWD", "SAZC": "Azimuth corregido", "SMTF": "Toolface Herramienta",
    "SGTF": "Gravity toolface", "SNS": "Posición Norte-Sur", "SEW": "Posición Este-Oeste",
    "SDLS": "Severidad Dogleg (DLS)", "SVS": "Sección Vertical",
    "MR1": "Resistividad Somera", "MR2": "Resistividad Profunda",
    "MG1": "Rayos Gamma formación", "MPO1": "Porosidad neutrón",
    "MFD": "Densidad (RHOB)", "DCBA": "Momento de Flexión",
    "DCTA": "Torque Promedio", "DCTX": "Torque Máximo", "DCWA": "PSB Promedio",
    "DCWX": "PSB Máximo", "MBPA": "Presión Anular PWD", "MBPI": "Presión Interna PWD",
    "TEMP": "Temperatura PWD", "ECD": "Densidad Equivalente Circulación PWD",
    "PLP": "Presión línea primaria MPD", "GSS": "Gas salida separador",
    "IG1": "Inyección gas 1", "IG2": "Inyección gas 2", "IG3": "Inyección gas 3",
    "PS": "Presión Separador", "PA": "Presión Anular", "PLS": "Presión Línea Secundaria",
    "TLP": "Temperatura Línea Primaria", "TLS": "Temperatura Línea Secundaria",
    "FIN": "Flujo Entrada Coriolis", "FSC": "Flujo Salida Coriolis",
    "TSC": "Temperatura Coriolis", "APE_CHO_A": "Apertura Choke A",
    "APE_CHO_B": "Apertura Choke B", "DEC": "Densidad Equivalente Circulación",
    "RIGTIME-09": "Marca temporal PWD", "RIGTIME-10": "Marca temporal Drill Doc",
    "RIGTIME-11": "Marca temporal Sistema General", "RIGTIME-12": "Marca temporal Cromatografía"
}

def sanitize_mnemonic(mnemonic: str) -> Tuple[bool, str, str]:
    if not mnemonic or not str(mnemonic).strip():
        return False, "", "El mnemónico no puede estar vacío."
    mnem = str(mnemonic).strip().upper()
    for ch in FORBIDDEN_MNEMONIC_CHARS:
        if ch in mnem:
            char_desc = "espacio en blanco" if ch == " " else f"'{ch}'"
            return False, mnem, f"El mnemónico contiene el caracter prohibido {char_desc}."
    return True, mnem, ""

def get_mnemonic_description(mnemonic: str) -> str:
    return WITSML_STANDARD_MNEMONICS.get(str(mnemonic).strip().upper(), "Mnemónico personalizado")

def is_time_channel(wits0_code: str, mnemonic: str = "", uom: str = "") -> bool:
    code_clean = str(wits0_code).replace(".", "").strip().zfill(4)
    mnem_clean = str(mnemonic).strip().upper()
    uom_clean = str(uom).strip().lower()
    return (
        code_clean in WITS0_TIME_CHANNELS
        or mnem_clean in ("TIME", "TRM", "TIME_DAY")
        or uom_clean in ("s", "min", "h", "datetime", "date time", "time")
        or "time" in mnem_clean.lower()
    )