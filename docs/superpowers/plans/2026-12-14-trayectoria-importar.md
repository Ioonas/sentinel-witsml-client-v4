# Importar trayectorias: plan de implementación

> **Para agentes:** usar superpowers:executing-plans. Los pasos usan casillas (`- [ ]`).

**Objetivo:** importar un survey desde un archivo, completarlo por curvatura mínima, validarlo y enviarlo con todos sus campos.
**Arquitectura:** dominio puro (`survey.py`), un adaptador de archivos (`survey_files.py`) y el diálogo de trayectoria existente.
**Tecnología:** Python 3.14, PySide6, lxml y zipfile (sin dependencias nuevas), pytest.
**Diseño:** `docs/superpowers/specs/2026-12-14-trayectoria-importar-design.md`

## Restricciones globales

- DLS en `dega/30m` (longitud en m) o `dega/100ft` (longitud en ft). Umbral de advertencia: 10°/30 m, es decir 3.048°/30 ft por cada 10 ft.
- Orden XSD tras `azi`: `dispNs`, `dispEw`, `vertSect`, `dls`.
- Los XML de entrada se leen sin red y sin entidades.

## Foco de revisión

1. Azimut que cruza 0/360° (359 → 1): el DLS debe ser pequeño, no de 358°. La prueba está en la tarea 1.
2. Estación vertical (incl 0) seguida de otra vertical: el factor de curvatura no debe dividir entre cero. La prueba está en la tarea 1.
3. Planilla con filas vacías, títulos antes de la cabecera y celdas de texto: se saltan con una nota. La prueba está en la tarea 2.
4. XLSX con cadenas compartidas y números guardados como texto. La prueba está en la tarea 2.
5. Agregar a una trayectoria existente con una MD menor que la última: error. La prueba está en la tarea 1.

### Tarea 1: Dominio del survey

**Archivos:** `features/witsml_transmission/domain/survey.py` y `tests/unit/test_survey.py`.

**Pruebas:**
- Un tramo vertical conserva TVD = MD.
- Un caso conocido de 0 a 30° en 100 m da el TVD de referencia.
- 359 → 1° da un DLS menor que 1.
- Las filas con un valor importado no se recalculan; se marcan en `computed` solo las que se calcularon.
- Una MD repetida o decreciente es un error.
- Una inclinación de 181° es un error.
- Un DLS mayor que el umbral es una advertencia.
- La diferencia de TVD es una advertencia.
- El punto de enlace desplaza los cálculos.

### Tarea 2: Lectura de archivos

**Archivos:** `features/witsml_transmission/adapters/survey_files.py` y `tests/unit/test_survey_files.py` (con un XLSX generado en la prueba con zipfile).

**Pruebas:**
- Alias en español e inglés.
- Unidad tomada de la cabecera.
- Hoja con un título antes de la cabecera.
- CSV con punto y coma.
- XML WITSML 1.4.1.1 con uom.
- Radianes convertidos a grados, con una nota.
- Archivo sin columnas reconocibles: un error claro.

### Tarea 3: Estación completa en el XML

**Archivos:** `objects.py` y `forms.py` (`StationRow` con ns, ew, vsec y dls); prueba en `tests/unit/test_forms.py`.

**Prueba:** el XML de la estación pasa la validación XSD con dispNs, dispEw, vertSect y dls.

### Tarea 4: Diálogo con importación, cálculo, hallazgos y vista previa

**Archivos:** `growing_dialogs.py`, `witsml_controller.py` (el punto de enlace) y `witsml_panel.py`; prueba en `tests/ui/test_survey_dialog.py`.

**Pruebas:**
- Importar un archivo llena la tabla.
- Calcular completa las celdas vacías y las marca.
- Un error de MD deshabilita Guardar.
- Una advertencia no lo deshabilita.
- La vista previa tiene puntos.
- Al agregar, el punto de enlace es la última estación.

### Tarea 5: Verificación

- [ ] Suite en vivo: crear una trayectoria importada desde un XLSX y luego agregarle estaciones; se lee de vuelta y se limpia.
- [ ] Capturas, documentación, Notion y push.
