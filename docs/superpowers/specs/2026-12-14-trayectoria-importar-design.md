# Fase 2: importar trayectorias desde Excel, CSV o XML y validar el survey

**Estado:** Aprobada (Jhon, 14-dic-2026: orden de fases aprobado y «Continua»). Origen: pestaña Trayectoria del cliente anterior (`trajectory_file_reader.py`, `trajectory_validation.py`).

## Intención

El operador recibe el survey de la compañía direccional en una planilla. Hoy en v4 tiene que copiar y pegar filas. El objetivo es que abra el archivo, vea las estaciones con lo que falta calculado y con los problemas señalados antes de enviar, y lo cargue a una trayectoria nueva o existente sin errores de unidades ni de orden.

## Objetivos

- **Importar** XLSX/XLSM, CSV/TXT y XML WITSML 1.4.1.1 (`trajectorys`). Las columnas se reconocen por alias en español e inglés, con la unidad tomada de la cabecera («MD (ft)», «Inc (°)», «DLS (°/100ft)»). Si el libro tiene varias hojas, se usa la primera que tenga MD, inclinación y azimut.
- **Calcular por curvatura mínima** lo que falte: TVD, N/S, E/W y DLS. Al agregar a una trayectoria existente, el punto de enlace es su última estación.
- **Validar el survey:**
  - Errores, que bloquean el envío:
    - MD no creciente o repetida.
    - Inclinación fuera de 0–180°.
    - Azimut fuera de 0–360°.
    - TVD mayor que la MD.
    - MD que no supera la última estación existente al agregar.
  - Advertencias, que no bloquean:
    - DLS mayor que 10°/30 m (dogleg sospechoso).
    - TVD importada que difiere más de 1 m de la calculada.
    - Salto de MD mayor que 150 m.
    - La primera estación de una trayectoria nueva no es «tie in point».
- **Enviar** `dispNs`, `dispEw`, `vertSect` y `dls` además de MD, TVD, inclinación y azimut, en el orden del esquema `cs_trajectoryStation`.
- **Vista previa** del survey: planta (N/S contra E/W) y perfil (TVD contra desplazamiento horizontal), para detectar a simple vista un azimut o una unidad equivocados.

## No objetivos

- Editar el modelo de error (ISCWSA) o campos de incertidumbre.
- Exportar a Excel.
- La validación del servidor sigue siendo la del DataStore; aquí solo se adelantan los errores comunes.

## Antiobjetivos

- Convertir unidades sin decirlo. Si se convierte (radianes a grados), se avisa.
- Reemplazar estaciones existentes por accidente. Se conserva la regla actual de UIDs libres.
- Inventar datos: lo calculado se distingue de lo importado.

## Enfoques considerados

1. **Dominio de survey puro, lectores de archivo como adaptadores, y el diálogo actual de trayectoria con «Importar archivo…», «Calcular» y vista previa (elegido).** Reutiliza las reglas de UID y de límites del formulario actual y deja el cálculo probado aparte de Qt.
2. **Portar la pestaña de trayectoria del cliente anterior** (unas 1,700 líneas con lector y validación). Duplica el flujo de crear y agregar que v4 ya tiene en el panel Servidor WMLS.
3. **Agregar openpyxl.** Es una dependencia nueva; un XLSX se lee con `zipfile` y `lxml`, que ya están. Se descarta.

## Diseño

- **`features/witsml_transmission/domain/survey.py`:**
  - `SurveyRow`: md, incl, azi y opcionales tvd, ns, ew, vsec, dls; además `computed: set` con los campos calculados.
  - `minimum_curvature(rows, tie_in=None, length_uom)`: completa lo que falta. El DLS va en dega/30m si la longitud es m, o en dega/100ft si es ft.
  - `survey_findings(rows, *, existing_last_md=None, new_trajectory) -> (errores, advertencias)`.
- **`features/witsml_transmission/adapters/survey_files.py`:** `read_survey(path) -> SurveyImport(rows, length_uom, angle_uom, notes, sheet)`. Los XLSX se leen con zipfile y lxml (sin red ni entidades) y se detecta la fila de cabecera.
- **`TrajectoryStation`** gana `disp_ns`, `disp_ew`, `vert_sect`, `dls` y `dls_uom`. `_station_xml` los emite en el orden del XSD.
- **`TrajectoryDialog`:**
  - Botón «Importar archivo…».
  - Columnas N/S, E/W, DLS y «Calculado».
  - Casilla «Completar con curvatura mínima».
  - Bloque de hallazgos: los errores deshabilitan Guardar; las advertencias no.
  - Pestaña «Vista previa».
- **Agregar estaciones:** `request_append` lee las estaciones completas y el diálogo recibe la última como punto de enlace.

## Lo que queda al constructor

Textos finales, tamaño de la vista previa y orden de columnas, dentro del estilo Industrial Slate.
