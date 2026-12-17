"""
Catálogo WITS → mnemónico, unidad WITSML y descripción. Dominio puro.

- WITS_CHANNELS: la especificación WITS estándar, 25 registros (wits_catalog.json, generado con
  tools/gen_wits_catalog.py). Manda sobre cualquier otra fuente.
- EXTENSIONS: canales que usan los equipos y no son WITS estándar: códigos fuera de la
  especificación (MPD 0156-0181, tiempo del equipo en los x99) o canales de reserva (SPARE)
  usados para otra medición. Vienen del cliente anterior y de las plantillas de servicio.
- WITS0_CATALOG: la vista simple código → (mnemónico, unidad, descripción) que usan el asistente
  y la tabla de mapeo: estándar sin reservas + extensiones.
"""
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple

_FILE = Path(__file__).with_name("wits_catalog.json")


@dataclass(frozen=True)
class WitsChannel:
    code: str
    record: int
    mnemonic: str
    long_mnemonic: str
    description: str
    description_es: str
    unit: str            # unidad WITSML con la que se envía (métrica)
    source_unit: str     # unidad en la que llega (difiere solo para KDN → kdaN)
    unit_fps: str
    wits_metric: str
    wits_fps: str
    note: str
    spare: bool


@dataclass(frozen=True)
class Extension:
    code: str
    mnemonic: str
    unit: str
    description: str
    services: Tuple[str, ...] = ()
    alternatives: Tuple[str, ...] = ()   # otros mnemónicos que algún servicio da al mismo código


def _load() -> Dict[str, WitsChannel]:
    data = json.loads(_FILE.read_text(encoding="utf-8"))
    return {c["code"]: WitsChannel(c["code"], c["record"], c["mnemonic"], c["long_mnemonic"], c["description"],
                                   c["description_es"], c["unit"], c["source_unit"], c["unit_fps"],
                                   c["wits_metric"], c["wits_fps"], c["note"], c["spare"])
            for c in data["channels"]}


WITS_CHANNELS: Dict[str, WitsChannel] = _load()
WITS_RECORDS: Dict[int, str] = {r["record"]: r["name_es"]
                                for r in json.loads(_FILE.read_text(encoding="utf-8"))["records"]}

# Catálogo del cliente anterior (histórico): solo se conserva lo que no es estándar.
_LEGACY: Dict[str, Tuple[str, str, str]] = {
    "0108": ('DBTM', 'm', 'Profundidad Agujero Desarrollada'),
    "0109": ('DMCK', 'm', ''),
    "0110": ('DMEA', 'm', 'Profundidad del Agujero desarrollada'),
    "0111": ('DVER', 'm', 'Profundidad del Agujero vertical'),
    "0112": ('BPOS', 'm', 'Posicion del Block'),
    "0113": ('ROPA', 'm/h', 'Ritmo de Penetracion (ROP)'),
    "0114": ('HKLA', 'Mgf', 'Carga del gancho'),
    "0115": ('HKLX', 'Mgf', 'ROP'),
    "0116": ('WOBA', 'Mgf', 'Peso sobre la barrena'),
    "0117": ('WOBX', 'Mgf', ''),
    "0118": ('TQA', 'kN.m', 'Torque'),
    "0119": ('TIME', 's', ''),
    "0120": ('RPMA', 'rpm', 'Velocidad de la Rotaria'),
    "0121": ('SPPA', 'kPa', 'Presion de bombeo'),
    "0122": ('CHKP', 'kPa', 'Presion Espacio Anular (TR)'),
    "0123": ('SPM1', '1/min', 'Emboladas por minuto bomba 1'),
    "0124": ('SPM2', '1/min', 'Emboladas por minuto bomba 2'),
    "0125": ('SPM3', '1/min', 'Emboladas por minuto bomba 3'),
    "0127": ('TVCA', 'm3', 'Volumen Ganado/Recuperado'),
    "0128": ('MFOP', '%', 'Flujo salida'),
    "0129": ('MFOA', 'L/min', 'Gasto a la salida'),
    "0130": ('MFIA', 'L/min', 'Gasto de entrada'),
    "0131": ('MDOA', 'g/cm3', 'Densidad salida'),
    "0132": ('MDIA', 'g/cm3', 'Densidad entrada'),
    "0133": ('MTOA', 'degC', 'Temperatura salida'),
    "0134": ('MTIA', 'degC', 'Temperatura entrada'),
    "0137": ('STKC', '1/min', 'Emboladas por minuto totales (EPMT)'),
    "0138": ('DCBA', 'N.m', 'Momento de Flexion'),
    "0139": ('DCTA', 'N.m', 'Torque Promedio'),
    "0140": ('DCTX', 'N.m', 'Unidades de Gas'),
    "0141": ('DCWA', 'kg', 'Tiempo de Atraso'),
    "0142": ('DCWX', 'kg', 'RPM Totales de Fondo'),
    "0143": ('TRPM', 'rpm', 'Velocidad de la Rotaria Total'),
    "0144": ('RPMF', 'rpm', 'RPM del motor de fondo'),
    "0156": ('PLP', 'Pa', 'Presion linea primaria'),
    "0157": ('GSS', 'm3/min', 'Gas de salida separador'),
    "0158": ('IG1', 'm3/min', 'Inyeccion de gas 1'),
    "0159": ('IG2', 'm3/min', 'Inyeccion de gas 2'),
    "0160": ('IG3', 'm3/min', 'Inyeccion de gas 3'),
    "0161": ('PS', 'Pa', 'Presión de Separador'),
    "0162": ('PA', 'Pa', 'Presión de Anular'),
    "0163": ('PLS', 'Pa', 'Presión de Linea de Secundaria'),
    "0164": ('TLP', 'degC', 'Temperatura de Linea Primaria'),
    "0165": ('TLS', 'degC', 'Temperatura de Linea Secundaria'),
    "0166": ('DSC', 'g/cm3', ''),
    "0167": ('FIN', 'm3/min', 'Flujo de Entrada Coriolis'),
    "0168": ('FSC', 'm3/min', 'Flujo de Salida Coriolis'),
    "0169": ('TSC', 'degC', 'Temperatura Coriolis'),
    "0170": ('APE_CHO_A', '%', 'Apertura de Choke A'),
    "0171": ('APE_CHO_B', '%', 'Apertura de Choke B'),
    "0172": ('PDIG', 'Pa', 'Presión Diferencial de Inyección de Gas'),
    "0173": ('TIG', 'degC', 'Temperatura de Inyección de Gas'),
    "0174": ('PMXGS', 'Pa', 'Presión Máxima de Gas de Salida'),
    "0175": ('PMXIG', 'Pa', 'Presión Máxima de Inyección de Gas'),
    "0176": ('PDGS', 'Pa', 'Presión Máxima de Inyección de Gas'),
    "0177": ('TGS', 'degC', 'Temperatura de Gas de Salida'),
    "0178": ('DEC', 'g/cm3', 'Densidad Equivalente de Circulación'),
    "0179": ('CLI', 'Pa', 'Controladora de Líquidos'),
    "0181": ('VGDLDS', 'm3', 'Volumen Ganado Liquidos Despues Separador'),
    "0199": ('TIME', 's', 'RIGTIME-10'),
    "0208": ('SPM1', '1/min', ''),
    "0209": ('SPM2', '1/min', ''),
    "0210": ('SPM3', '1/min', ''),
    "0214": ('STK_TOTAL', 'Euc', ''),
    "0508": ('VOL_PIT_ACT', 'm3', ''),
    "0509": ('VOL_PIT_TOT', 'm3', ''),
    "0510": ('GAIN_LOSS', 'm3', ''),
    "0708": ('DSVM', 'm', 'Profundidad Desarrollada del MWD'),
    "0709": ('DSVV', 'm', 'Profundidad Vertical del MWD'),
    "0713": ('SINC', 'dega', 'Angulo de Inclinacion'),
    "0715": ('SAZC', 'dega', 'Azimuth (corregido)'),
    "0716": ('SMTF', 'dega', 'Orientacion Cara Herramienta/Toolface'),
    "0717": ('SGTF', 'dega', 'Gravedad cara herramienta/Gravity toolface'),
    "0718": ('SNS', 'm', 'Posicion Norte-Sur'),
    "0719": ('SEW', 'm', 'Posicion Este-Oeste'),
    "0720": ('SOLS', 'dega/30m', 'Severidad'),
    "0722": ('SVS', 'm', 'Seccion Vertical'),
    "0815": ('MR1', 'ohm.m', 'Resistividad Somera'),
    "0819": ('MR2', 'ohm.m', 'Resistividad Profunda'),
    "0823": ('MG1', 'gAPI', 'Rayos Gamma'),
    "0831": ('MPO1', '%', 'Porosidad neutron'),
    "0841": ('MFD', 'g/cm3', 'Densidad (RHOB)'),
    "0844": ('MCLP', 'mm', ''),
    "0852": ('VAXIAL', 'm/s2', ''),
    "0853": ('VLAT', 'm/s2', ''),
    "0854": ('MSR1', 'us/m', ''),
    "0913": ('MBPA', 'kPa', 'Presion Anular'),
    "0914": ('MBP', 'kPa', 'Presion Interna'),
    "0926": ('ECD', 'g/cm3', 'ECD'),
    "0928": ('TEMP', 'degC', 'Temperatura'),
    "0950": ('ROP', 'm/h', ''),
    "1050": ('RPM', 'rpm', ''),
    "1051": ('DBTM', 'm', ''),
    "1052": ('WOB', 'klbf', ''),
    "1055": ('DMEA', 'm', ''),
    "1110": ('TVT', 'm3', 'Volúmen de presas totales 11'),
    "1115": ('TV01', 'm3', 'Volumen de presas de asentamiento'),
    "1116": ('TV02', 'm3', 'Volumen de presa de mezclado'),
    "1117": ('TV03', 'm3', 'Volumen de presa de succion'),
    "1118": ('TV04', 'm3', 'Volumen de presa ecologica'),
    "1119": ('TV05', 'm3', 'Volumen de presa de baches'),
    "1120": ('TV06', 'm3', 'Volumen de presa auxiliar 01'),
    "1121": ('TV07', 'm3', 'Volumen de presa auxiliar 02'),
    "1129": ('TTV1', 'm3', 'Tanque de Viajes'),
    "1212": ('METH', 'ppm', 'Metano'),
    "1213": ('ETH', 'ppm', 'Etano'),
    "1214": ('PRP', 'ppm', 'Propano'),
    "1215": ('IBUT', 'ppm', 'Isobutano'),
    "1216": ('NBUT', 'ppm', 'N-butano'),
    "1217": ('IPEN', 'ppm', 'Isopentano'),
    "1218": ('NPEN', 'ppm', 'Nor-pentano'),
    "1222": ('CO2', 'ppm', 'Dioxido de Carbono'),
    "1250": ('H2S1', 'ppm', ''),
    "1251": ('H2S2', 'ppm', ''),
    "1252": ('H2S3', 'ppm', ''),
    "1253": ('H2S4', 'ppm', ''),
    "1712": ('CPPA', 'Pa', 'Presion de bombeo de cemento'),
    "1716": ('CFIA', 'L/min', 'Gasto de flujo de cemento entrando'),
    "1719": ('CDIA', 'g/cm3', 'Densidad de lechada del cemento entrante'),
    "1721": ('ECDC', 'g/cm3', 'Densidad equivalente de circulacion en la zapata'),
    "1728": ('CIVL', 'm3', 'Volumen individual de cemento bombeado'),
    "1730": ('CTVL', 'm3', 'Volumen total de cemento bombeado'),
    "1812": ('SPPA', 'kPa', ''),
    "1813": ('CHKP', 'kPa', ''),
    "1815": ('FLOWIN', 'L/min', ''),
    "1821": ('GAS_TOTAL', '%', ''),
    "1899": ('TIME', 's', ''),
}

# Códigos que el cliente anterior trataba como canales de tiempo.
WITS0_TIME_CODES = frozenset(['0119', '0141', '0199', '0238', '0738', '1119', '1219', '1719', '1899'])

# Perfiles de servicio: nombre → [(código, mnemónico, unidad, descripción)]
SERVICE_PROFILES: Dict[str, List[Tuple[str, str, str, str]]] = {
    'Flex (Canales sin estándar)': [
    ],
    'Cementación_RN': [
        ('1712', 'CPPA', 'Pa', 'Presion de bombeo de cemento'),
        ('1716', 'CFIA', 'm3/min', 'Gasto de flujo de cemento entrando'),
        ('1719', 'CDIA', 'g/cm3', 'Densidad de lechada del cemento entrante'),
        ('1721', 'ECDC', 'g/cm3', 'Densidad equivalente de circulacion en la zapata'),
        ('1728', 'CIVL', 'm3', 'Volumen individual de cemento bombeado'),
        ('1730', 'CTVL', 'm3', 'Volumen total de cemento bombeado'),
        ('1799', 'TIME', 's', 'Tiempo de Operación'),
    ],
    'Cromatografía_Depth': [
        ('1208', 'DCHM', 'm', 'Profundidad de la muestra del cromatógrafo (retorno, lag depth)'),
        ('1210', 'DBTM12', 'm', 'Profundidad de la barrena (mdbmr)'),
        ('1212', 'METH', 'ppm', 'Metano'),
        ('1213', 'ETH', 'ppm', 'Etano'),
        ('1214', 'PRP', 'ppm', 'Propano'),
        ('1215', 'IBUT', 'ppm', 'Isobutano'),
        ('1216', 'NBUT', 'ppm', 'N-butano'),
        ('1217', 'IPEN', 'ppm', 'Isopentano'),
        ('1218', 'NPEN', 'ppm', 'Nor-pentano'),
        ('1222', 'CO2', 'ppm', 'Dioxido de Carbono'),
    ],
    'Cromatografía_Time': [
        ('1208', 'DCHM', 'm', 'Profundidad de la muestra del cromatógrafo (retorno, lag depth)'),
        ('1212', 'METH', 'ppm', 'Metano'),
        ('1213', 'ETH', 'ppm', 'Etano'),
        ('1214', 'PRP', 'ppm', 'Propano'),
        ('1215', 'IBUT', 'ppm', 'Isobutano'),
        ('1216', 'NBUT', 'ppm', 'N-butano'),
        ('1217', 'IPEN', 'ppm', 'Isopentano'),
        ('1218', 'NPEN', 'ppm', 'Nor-pentano'),
        ('1219', 'EPEN', 'ppm', 'Neo-pentano'),
        ('1220', 'IHEX', 'ppm', 'Isohexano'),
        ('1221', 'NHEX', 'ppm', 'N-hexano'),
        ('1222', 'CO2', 'ppm', 'Dioxido de Carbono'),
        ('1299', 'RIGTIME-12', 's', 'RIGTIME-12'),
    ],
    'Depth_RN': [
        ('0110', 'DMEA', 'm', 'Profundidad del Agujero desarrollada'),
        ('0111', 'DVER', 'm', 'Profundidad del Agujero vertical'),
        ('0112', 'BPOS', 'm', 'Posicion del Block'),
        ('0113', 'ROPA', 'min/m', 'Ritmo de Penetracion (ROP)'),
        ('0114', 'HKLA', 'kg', 'Carga del gancho'),
        ('0115', 'ROP', 'm/h', 'ROP'),
        ('0116', 'WOBA', 'kg', 'Peso sobre la barrena'),
        ('0118', 'TQA', 'N.m', 'Torque'),
        ('0120', 'RPMA', 'rpm', 'Velocidad de la Rotaria'),
        ('0121', 'SPPA', 'Pa', 'Presion de bombeo'),
        ('0122', 'CHKP', 'Pa', 'Presion Espacio Anular (TR)'),
        ('0123', 'SPM1', '1/min', 'Emboladas por minuto bomba 1'),
        ('0124', 'SPM2', '1/min', 'Emboladas por minuto bomba 2'),
        ('0125', 'SPM3', '1/min', 'Emboladas por minuto bomba 3'),
        ('0126', 'TVA', 'm3', 'Volumen presas activo'),
        ('0127', 'TVCA', 'm3', 'Volumen Ganado/Recuperado'),
        ('0128', 'MFOP', '%', 'Flujo salida'),
        ('0129', 'MFOA', 'm3/min', 'Gasto a la salida'),
        ('0130', 'MFIA', 'm3/min', 'Gasto de entrada'),
        ('0131', 'MDOA', 'g/cm3', 'Densidad salida'),
        ('0132', 'MDIA', 'g/cm3', 'Densidad entrada'),
        ('0133', 'MTOA', 'degC', 'Temperatura salida'),
        ('0134', 'MTIA', 'degC', 'Temperatura entrada'),
        ('0137', 'STKC', '1/min', 'Emboladas por minuto totales (EPMT)'),
        ('0140', 'GASA', 'ppm', 'Unidades de Gas'),
        ('0141', 'TRM', 'min', 'Tiempo de Atraso'),
        ('0142', 'RPMC', 'rpm', 'RPM Totales de Fondo'),
        ('0143', 'TRPM', 'rpm', 'Velocidad de la Rotaria Total'),
        ('0144', 'RPMF', 'rpm', 'RPM del motor de fondo'),
        ('0190', 'TQE', 'A', 'Torque Electrico'),
        ('0198', 'TVT', 'm3', 'Volúmen de presas totales'),
    ],
    'Depth_Filtro': [
        ('0110', 'DMEA', 'm', 'Profundidad del Agujero desarrollada'),
        ('0111', 'DVER', 'm', 'Profundidad del Agujero vertical'),
        ('0112', 'BPOS', 'm', 'Posicion del Block'),
        ('0113', 'ROPA', 'min/m', 'Ritmo de Penetracion (ROP)'),
        ('0114', 'HKLA', 'kg', 'Carga del gancho'),
        ('0115', 'ROP', 'm/h', 'ROP'),
        ('0116', 'WOBA', 'kg', 'Peso sobre la barrena'),
        ('0118', 'TQA', 'N.m', 'Torque'),
        ('0120', 'RPMA', 'rpm', 'Velocidad de la Rotaria'),
        ('0121', 'SPPA', 'Pa', 'Presion de bombeo'),
        ('0122', 'CHKP', 'Pa', 'Presion Espacio Anular (TR)'),
        ('0123', 'SPM1', '1/min', 'Emboladas por minuto bomba 1'),
        ('0124', 'SPM2', '1/min', 'Emboladas por minuto bomba 2'),
        ('0125', 'SPM3', '1/min', 'Emboladas por minuto bomba 3'),
        ('0126', 'TVA', 'm3', 'Volumen presas activo'),
        ('0127', 'TVCA', 'm3', 'Volumen Ganado/Recuperado'),
        ('0128', 'MFOP', '%', 'Flujo salida'),
        ('0129', 'MFOA', 'm3/min', 'Gasto a la salida'),
        ('0130', 'MFIA', 'm3/min', 'Gasto de entrada'),
        ('0131', 'MDOA', 'g/cm3', 'Densidad salida'),
        ('0132', 'MDIA', 'g/cm3', 'Densidad entrada'),
        ('0133', 'MTOA', 'degC', 'Temperatura salida'),
        ('0134', 'MTIA', 'degC', 'Temperatura entrada'),
        ('0137', 'STKC', '1/min', 'Emboladas por minuto totales (EPMT)'),
        ('0140', 'GASA', 'ppm', 'Unidades de Gas'),
        ('0141', 'TRM', 'min', 'Tiempo de Atraso'),
        ('0142', 'RPMC', 'rpm', 'RPM Totales de Fondo'),
        ('0143', 'TRPM', 'rpm', 'Velocidad de la Rotaria Total'),
        ('0144', 'RPMF', 'rpm', 'RPM del motor de fondo'),
        ('0190', 'TQE', 'A', 'Torque Electrico'),
        ('0198', 'TVT', 'm3', 'Volúmen de presas totales'),
        ('1110', 'TVT11', 'm3', 'Volúmen de presas totales 11'),
        ('1199', 'DMEA11', 'm', 'Profundidad Medida 11'),
    ],
    'Drill_Doc_Depth_RN': [
        ('0108', 'DBTM', 'm', 'Profundidad de la barrena medida (MD)'),
        ('0138', 'DCBA', 'N.m', 'Momento de Flexion'),
        ('0139', 'DCTA', 'N.m', 'Torque Promedio'),
        ('0140', 'DCTX', 'N.m', 'Torque Maximo'),
        ('0141', 'DCWA', 'kg', 'PSB Promedio'),
        ('0142', 'DCWX', 'kg', 'PSB Maximo'),
    ],
    'Drill_Doc_Time_RN': [
        ('0138', 'DCBA', 'N.m', 'Momento de Flexion'),
        ('0139', 'DCTA', 'N.m', 'Torque Promedio'),
        ('0140', 'DCTX', 'N.m', 'Torque Maximo'),
        ('0141', 'DCWA', 'kg', 'PSB Promedio'),
        ('0142', 'DCWX', 'kg', 'PSB Maximo'),
        ('0199', 'RIGTIME-10', 's', 'RIGTIME-10'),
    ],
    'Hta_de_Fondo_RN': [
        ('0708', 'DSVM', 'm', 'Profundidad Desarrollada del MWD'),
        ('0709', 'DSVV', 'm', 'Profundidad Vertical del MWD'),
        ('0713', 'SINC', 'dega', 'Angulo de Inclinacion'),
        ('0714', 'SAZU', 'dega', 'Azimuth'),
        ('0715', 'SAZC', 'dega', 'Azimuth (corregido)'),
        ('0716', 'SMTF', 'dega', 'Orientacion Cara Herramienta/Toolface'),
        ('0717', 'SGTF', 'dega', 'Gravedad cara herramienta/Gravity toolface'),
        ('0718', 'SNS', 'm', 'Posicion Norte-Sur'),
        ('0719', 'SEW', 'm', 'Posicion Este-Oeste'),
        ('0720', 'SDLS', 'dega/30m', 'Severidad'),
        ('0722', 'SVS', 'm', 'Seccion Vertical'),
        ('0808', 'DMEA8', 'm', 'Profundidad Agujero Desarrollada'),
        ('0809', 'DVER8', 'm', 'Profundidad Agujero Vertical'),
        ('0813', 'DR1M', 'm', 'Profundidad sensor (Somera)'),
        ('0814', 'DR1V', 'm', 'Profundidad Vertical sensor (Somera)'),
        ('0815', 'MR1', 'ohm.m', 'Resistividad Somera'),
        ('0817', 'DR2M', 'm', 'Profundidad sensor (Profunda)'),
        ('0818', 'DR2V', 'm', 'Profundidad Vertical sensor (Profunda)'),
        ('0819', 'MR2', 'ohm.m', 'Resistividad Profunda'),
        ('0821', 'DG1M', 'm', 'Profundidad Sensor (Rayos Gamma)'),
        ('0822', 'DG1V', 'm', 'Profundidad vertical Sensor (Rayos Gamma)'),
        ('0823', 'MG1', 'gAPI', 'Rayos Gamma'),
        ('0829', 'DP1M', 'm', 'Profundidad Sensor (Porosidad Neutron)'),
        ('0830', 'DP1V', 'm', 'Profundidad vertical Sensor (Porosidad Neutron)'),
        ('0831', 'MPO1', '%', 'Porosidad neutron'),
        ('0839', 'DFDM', 'm', 'Profundidad Sensor (RHOB)'),
        ('0840', 'DFDV', 'm', 'Profundidad vertical Sensor (RHOB)'),
        ('0841', 'MFD', 'g/cm3', 'Densidad (RHOB)'),
        ('0842', 'DCLM', 'm', 'Profundidad Sensor (Diametro agujero)'),
        ('0843', 'DCLV', 'm', 'Profundidad vertical Sensor (Diametro agujero)'),
    ],
    'MPD_RN': [
        ('0199', 'TIME', '', 'Tiempo de Registro'),
        ('0156', 'PLP', 'Pa', 'Presion linea primaria'),
        ('0157', 'GSS', 'm3/min', 'Gas de salida separador'),
        ('0158', 'IG1', 'm3/min', 'Inyeccion de gas 1'),
        ('0159', 'IG2', 'm3/min', 'Inyeccion de gas 2'),
        ('0160', 'IG3', 'm3/min', 'Inyeccion de gas 3'),
        ('0161', 'PS', 'Pa', 'Presión de Separador'),
        ('0162', 'PA', 'Pa', 'Presión de Anular'),
        ('0163', 'PLS', 'Pa', 'Presión de Linea de Secundaria'),
        ('0164', 'TLP', 'degC', 'Temperatura de Linea Primaria'),
        ('0165', 'TLS', 'degC', 'Temperatura de Linea Secundaria'),
        ('0167', 'FIN', 'm3/min', 'Flujo de Entrada Coriolis'),
        ('0168', 'FSC', 'm3/min', 'Flujo de Salida Coriolis'),
        ('0169', 'TSC', 'degC', 'Temperatura Coriolis'),
        ('0170', 'APE_CHO_A', '%', 'Apertura de Choke A'),
        ('0171', 'APE_CHO_B', '%', 'Apertura de Choke B'),
        ('0172', 'PDIG', 'Pa', 'Presión Diferencial de Inyección de Gas'),
        ('0173', 'TIG', 'degC', 'Temperatura de Inyección de Gas'),
        ('0174', 'PMXGS', 'Pa', 'Presión Máxima de Gas de Salida'),
        ('0175', 'PMXIG', 'Pa', 'Presión Máxima de Inyección de Gas'),
        ('0176', 'PDGS', 'Pa', 'Presión Máxima de Inyección de Gas'),
        ('0177', 'TGS', 'degC', 'Temperatura de Gas de Salida'),
        ('0178', 'DEC', 'g/cm3', 'Densidad Equivalente de Circulación'),
        ('0179', 'CLI', 'Pa', 'Controladora de Líquidos'),
        ('0181', 'VGDLDS', 'm3', 'Volumen Ganado Liquidos Despues Separador'),
    ],
    'PWD_Time_RN': [
        ('0913', 'MBPA', 'Pa', 'Presion Anular'),
        ('0914', 'MBPI', 'Pa', 'Presion Interna'),
        ('0928', 'TEMP', 'degC', 'Temperatura'),
        ('0926', 'ECD', 'g/cm3', 'ECD'),
        ('0999', 'RIGTIME-09', 's', 'RIGTIME-09'),
    ],
    'Time_RN': [
        ('0107', 'ACTC', 'Euc', 'Codigo de Actividad'),
        ('0108', 'DBTM', 'm', 'Profundidad de la barrena (mdbmr)'),
        ('0110', 'DMEA', 'm', 'Profundidad desarrollada (mdbmr)'),
        ('0111', 'DVER', 'm', 'Profundidad vertical (mvbmr)'),
        ('0112', 'BPOS', 'm', 'Posicion del Block'),
        ('0113', 'ROPA', 'min/m', 'Ritmo de penetracion (ROP)'),
        ('0114', 'HKLA', 'kg', 'Carga del gancho'),
        ('0115', 'ROP', 'm/h', 'ROP'),
        ('0116', 'WOBA', 'kg', 'Peso sobre la barrena'),
        ('0118', 'TQA', 'N.m', 'Torque'),
        ('0120', 'RPMA', 'rpm', 'Velocidad de la Rotaria'),
        ('0121', 'SPPA', 'Pa', 'Presion de Bombeo'),
        ('0122', 'CHKP', 'Pa', 'Presion espacio anular (TR)'),
        ('0123', 'SPM1', '1/min', 'Emboladas por minuto bomba 1'),
        ('0124', 'SPM2', '1/min', 'Emboladas por minuto bomba 2'),
        ('0125', 'SPM3', '1/min', 'Emboladas por minuto bomba 3'),
        ('0127', 'TVCA', 'm3', 'Volumen ganado/recuperado'),
        ('0128', 'MFOP', '%', 'Flujo de salida'),
        ('0129', 'MFOA', 'm3/min', 'Gasto a la salida'),
        ('0130', 'MFIA', 'm3/min', 'Gasto (de entrada)'),
        ('0131', 'MDOA', 'g/cm3', 'Densidad Salida'),
        ('0132', 'MDIA', 'g/cm3', 'Densidad Entrada'),
        ('0133', 'MTOA', 'degC', 'Temperatura Salida'),
        ('0134', 'MTIA', 'degC', 'Temperatura Entrada'),
        ('0137', 'STKC', '1/min', 'Emboladas por minuto totales'),
        ('0139', 'DRTM', 'm', 'Profundidad de atraso'),
        ('0140', 'GASA', 'ppm', 'Unidades de Gas'),
        ('0141', 'TRM', 'min', 'Tiempo de atraso'),
        ('0142', 'RPMC', 'rpm', 'RPM Totales de fondo'),
        ('0143', 'TRPM', 'rpm', 'Velocidad de la Rotaria total'),
        ('0144', 'RPMF', 'rpm', 'RPM del motor de fondo'),
        ('0149', 'STKA', 'Euc', 'Emboladas acumuladas'),
        ('0190', 'TQE', 'A', 'Torque Electrico'),
        ('0199', 'TIME', 's', 'TIME'),
        ('1110', 'TVT', 'm3', 'Volumen de presas totales'),
        ('1115', 'TV01', 'm3', 'Volumen de presas de asentamiento'),
        ('1116', 'TV02', 'm3', 'Volumen de presa de mezclado'),
        ('1117', 'TV03', 'm3', 'Volumen de presa de succion'),
        ('1118', 'TV04', 'm3', 'Volumen de presa ecologica'),
        ('1119', 'TV05', 'm3', 'Volumen de presa de baches'),
        ('1120', 'TV06', 'm3', 'Volumen de presa auxiliar 01'),
        ('1121', 'TV07', 'm3', 'Volumen de presa auxiliar 02'),
        ('1122', 'TV08', 'm3', 'Volumen de presa auxiliar 03'),
        ('1123', 'TV09', 'm3', 'Volumen de presa auxiliar 04'),
        ('1124', 'TV10', 'm3', 'Volumen de presa auxiliar 05'),
        ('1125', 'TV11', 'm3', 'Volumen de presa auxiliar 06'),
        ('1129', 'TTV1', 'm3', 'Tanque de Viajes'),
        ('1199', 'RIGTIME-11', 's', 'RIGTIME-11'),
    ],
}


# Códigos estándar que algunos equipos usan a propósito para otra medición; se conservan como
# extensión y el tooltip avisa que no coinciden con WITS.
#   0115 HKLX → ROP en m/h (Depth/Time_RN), 0138-0140 LSTK/DRTM/GASA → Drill Doc,
#   1210 DCHR (fecha de la muestra) → DBTM12, profundidad de la barrena (cromatografía).
_REDEFINED = {"0115", "0138", "0139", "0140", "1210"}


def _extensions() -> Dict[str, Extension]:
    """Un código no estándar toma el mnemónico que usan más plantillas; el catálogo viejo desempata."""
    from collections import Counter

    def is_extension(code: str) -> bool:
        std = WITS_CHANNELS.get(code)
        return std is None or std.spare or code in _REDEFINED

    uses: Dict[str, List[Tuple[str, str, str, str]]] = {}
    for service, items in SERVICE_PROFILES.items():
        for code, mnem, unit, desc in items:
            if is_extension(code):
                uses.setdefault(code, []).append((service, mnem, unit, desc))
    out: Dict[str, Extension] = {}
    for code in sorted(set(uses) | {c for c in _LEGACY if is_extension(c)}):
        found = uses.get(code, [])
        legacy = _LEGACY.get(code)
        counts = Counter(m for _, m, _, _ in found)
        if legacy:
            counts[legacy[0]] += 0.5  # desempate a favor del catálogo anterior
        mnem = counts.most_common(1)[0][0]
        same = [u for u in found if u[1] == mnem]
        unit = same[0][2] if same else legacy[1]
        desc = next((d for _, _, _, d in same if d), legacy[2] if legacy and legacy[0] == mnem else "")
        out[code] = Extension(code, mnem, unit, desc, tuple(dict.fromkeys(s for s, _, _, _ in found)),
                              tuple(m for m in counts if m != mnem))
    return out


EXTENSIONS: Dict[str, Extension] = _extensions()

WITS0_CATALOG: Dict[str, Tuple[str, str, str]] = {
    **{c.code: (c.mnemonic, c.unit, c.description_es or c.description)
       for c in WITS_CHANNELS.values() if not c.spare},
    **{e.code: (e.mnemonic, e.unit, e.description) for e in EXTENSIONS.values()
       if e.code not in WITS_CHANNELS or WITS_CHANNELS[e.code].spare},
}


def source_unit(code: str) -> str:
    """Unidad en la que llega el canal (kdaN para los KDN de WITS); si no se conoce, la de envío."""
    std = WITS_CHANNELS.get(code)
    if std is not None and not std.spare:
        return std.source_unit
    return WITS0_CATALOG.get(code, ("", "", ""))[1]


def legacy_native_unit(code: str) -> str:
    """Unidad en la que el cliente anterior suponía que llegaba el código (su catálogo WITS0)."""
    return _LEGACY.get(code, ("", "", ""))[1]


def describe_code(code: str) -> str:
    """Texto para tooltips: qué es el código según WITS y, si aplica, cómo lo usan los equipos."""
    std = WITS_CHANNELS.get(code)
    ext = EXTENSIONS.get(code)
    parts = []
    if std is not None:
        head = f"WITS {code} · registro {std.record} ({WITS_RECORDS.get(std.record, '')}): {std.mnemonic}"
        parts.append(f"{head} — {std.description_es or std.description}")
        units = " / ".join(u for u in (std.wits_metric, std.wits_fps) if u and not u.startswith("-"))
        if units:
            parts.append(f"Unidades WITS: {units}")
        if std.note:
            parts.append(std.note)
    else:
        parts.append(f"{code}: fuera de la especificación WITS estándar")
    if ext is not None:
        where = f" en {', '.join(ext.services)}" if ext.services else ""
        parts.append(f"Extensión del equipo{where}: {ext.mnemonic} — {ext.description}".rstrip(" —"))
        if std is not None and not std.spare and code in _REDEFINED:
            parts.append(f"Atención: redefine el código estándar ({std.mnemonic}); el servidor recibirá {ext.mnemonic}")
        if ext.alternatives:
            parts.append(f"Otros equipos lo usan como: {', '.join(ext.alternatives)}")
    return "\n".join(parts)

