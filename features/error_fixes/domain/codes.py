"""
Códigos WMLS en español: título corto y qué significa para el operador.

Base: mensajes de WMLS_GetBaseMsg del DataStore (docs/referencia/getbasemsg-datastore-2026-12-15.json)
y reglas propias del servidor (docs/datos-de-creacion.md). −425, −440, −441, −442 y −452 los usa el
servidor aunque GetBaseMsg responde «Unknown error code» (anotado para el equipo del DataStore).
"""
TEXTS = {
    -401: ("Falta el elemento raíz plural", "El XML debe empezar con el elemento plural (por ejemplo <logs>)."),
    -403: ("Falta el espacio de nombres WITSML", "El XML debe declarar el namespace de WITSML 1.4.1.1."),
    -405: ("El objeto ya existe", "Ya hay un objeto del mismo tipo con esos UID en el servidor."),
    -406: ("Faltan UID", "En un alta deben ir los UID del objeto, de sus padres y de sus elementos hijos."),
    -409: ("El XML no cumple el esquema", "El servidor validó el XML contra el esquema de escritura y no cumple: "
                                         "un elemento falta, sobra o está en otro orden."),
    -411: ("OptionsIn mal escrito", "Las opciones deben ir como clave=valor separadas por punto y coma."),
    -412: ("El resultado no cumpliría el esquema", "Después de aplicar el cambio, el objeto no cumpliría el esquema "
                                                   "de escritura (por ejemplo, quedaría sin un elemento obligatorio)."),
    -413: ("Tipo de objeto no admitido", "El servidor no admite ese tipo de objeto (ver GetCap)."),
    -414: ("Sin permiso", "La cuenta no tiene permiso para esta operación en ese objeto."),
    -415: ("UID del objeto faltante", "El XML debe indicar los UID de un solo objeto."),
    -416: ("UID vacío en un borrado", "Un borrado no puede llevar un atributo uid vacío."),
    -417: ("uom vacío en un borrado", "Un borrado no puede llevar un atributo uom vacío."),
    -425: ("Opción no válida para esta función", "El servidor no acepta esa combinación de opciones."),
    -432: ("Tiene objetos que dependen de él", "El servidor no borra en cascada: hay que borrar primero los objetos "
                                               "hijos."),
    -433: ("El objeto no existe", "No hay un objeto con esos UID en el servidor para actualizarlo."),
    -440: ("Opción desconocida", "OptionsIn trae una palabra clave que el servidor no reconoce."),
    -441: ("Valor de opción no válido", "Una opción de OptionsIn tiene un valor que el servidor no acepta."),
    -442: ("Opción no admitida", "El servidor no admite esa opción."),
    -443: ("Unidad desconocida", "La unidad no está en el diccionario de unidades WITSML."),
    -449: ("Falta la curva índice", "Al agregar datos a un log, la curva índice debe ir en mnemonicList."),
    -452: ("unitList no coincide con las curvas", "Las unidades de unitList deben ser las de cada curva en "
                                                  "logCurveInfo, en el mismo orden."),
    -453: ("Falta la unidad", "Toda medida debe llevar su unidad (atributo uom)."),
    -456: ("Demasiados datos en un envío", "El lote supera maxDataNodes o maxDataPoints del servidor."),
    -481: ("Falta el objeto padre", "El pozo o el wellbore al que pertenece el objeto no existe en el servidor."),
    -1001: ("Error del servidor al guardar", "El servidor no pudo guardar los datos. Si se repite, avisa al "
                                             "administrador del DataStore con el ID de correlación."),
    -1003: ("Error del servidor al actualizar", "El servidor no pudo actualizar. Si se repite, avisa al administrador "
                                                "con el ID de correlación."),
    -1004: ("Error del servidor al borrar", "El servidor no pudo borrar. Si se repite, avisa al administrador con el "
                                            "ID de correlación."),
    -1005: ("Tiempo de transacción agotado", "El servidor tardó demasiado; vuelve a intentar o envía menos datos."),
    -1006: ("Documento demasiado grande", "El XML supera el tamaño máximo que acepta el servidor."),
    -1051: ("Filas con valores de más o de menos", "Cada fila debe tener tantos valores como curvas en "
                                                   "mnemonicList."),
    -1056: ("Filas fuera de orden", "Las filas deben ir ordenadas por el índice en la dirección del log, sin "
                                    "repetir índices."),
    -1057: ("Tipo de la curva índice", "La curva índice debe ser numérica en un log de profundidad y fecha-hora en "
                                       "uno de tiempo."),
    -1058: ("Tope mayor que la base", "En un intervalo del mudLog el tope (mdTop) no puede ser mayor que la base "
                                      "(mdBottom)."),
    -1059: ("Log con datos y sin curvas", "Un log con filas debe definir sus curvas en logCurveInfo."),
}
