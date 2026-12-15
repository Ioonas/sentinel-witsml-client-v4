# Asistente de mapeo y puerta de licencias: plan de implementación

> **Para agentes:** usar superpowers:executing-plans. Los pasos usan casillas (`- [ ]`).

**Objetivo:** asistente de 3 pasos que crea o amplía perfiles de mapeo, con conversión de unidades calculada, más una puerta de licencias preparada para el SLA.

**Arquitectura:** dominio puro (`conversion.py`, `wizard.py`, `shared/licensing.py`) probado con pytest; un diálogo Qt fino que usa el dominio; el controlador WITS0 guarda la última trama por fuente.

**Tecnología:** Python 3.14, PySide6, lxml (solo en el script generador), pytest con `QT_QPA_PLATFORM=offscreen`.

**Diseño:** `docs/superpowers/specs/2026-12-14-asistente-mapeo-design.md`

## Restricciones globales

- Fórmula de fila: `valor × factor + desplazamiento` (sin cambios en `build_row`).
- Identificadores de módulo: `core`, `serial`, `multi_server`, `trajectory`, `reporting`, `uom_conversion`, `advanced_routing`.
- Puerta por omisión `AllowAllGate`: nada se bloquea hoy.
- Textos de interfaz en español; estilos de `ui/styles`.

## Foco de revisión

1. Conversión entre magnitudes distintas (psi → m): debe devolver `None`, nunca un factor. La prueba vive en la tarea 1.
2. Temperatura degF → degC: tiene desplazamiento, no basta un factor. La prueba vive en la tarea 1.
3. Valor en vivo no numérico o ausente: la fila se muestra con "—" y el asistente no falla. La prueba vive en la tarea 3.
4. "Agregar al perfil abierto" con un código ya mapeado: la fila sale marcada como "ya mapeado" y no se duplica al aplicar. La prueba vive en la tarea 3.
5. Puerta que niega `advanced_routing`: un código repetido vuelve a ser un error. La prueba vive en la tarea 2.

---

### Tarea 1: Conversión de unidades desde el diccionario

**Archivos:** crear `tools/gen_conversions.py`, `features/channel_mapping/domain/witsml_conversions.json`, `features/channel_mapping/domain/conversion.py`; prueba en `tests/unit/test_conversion.py`.

**Produce:** `conversion(src: str, dst: str) -> Optional[Tuple[float, float]]`, con (a, b) tales que `y = a·x + b`, y `targets(src: str) -> List[str]`, que devuelve las unidades no obsoletas de la misma magnitud, ordenadas.

- [ ] Pruebas:
  - `conversion("psi","kPa")` ≈ (6.894757, 0)
  - `conversion("degF","degC")` ≈ (5/9, -160/9)
  - `conversion("psi","m") is None`
  - `conversion("m","m") == (1.0, 0.0)`
  - `"kPa" in targets("psi")`
- [ ] Verificar que fallan, generar el JSON (`{símbolo: [base, A, B, C, D]}`, con `Factor` → A=0, B=f, C=1, D=0, `Fraction` → B=num, C=den) e implementar. Se omiten las fórmulas con D≠0.
- [ ] Verificar que pasan y hacer commit.

### Tarea 2: Puerta de licencias y regla de sensor compartido

**Archivos:** crear `shared/licensing.py`; modificar `features/channel_mapping/domain/mapping.py`; prueba en `tests/unit/test_licensing.py`.

**Produce:** `Module`, `MODULE_LABELS`, `LicenseGate` (Protocol `allows(module) -> bool`), `AllowAllGate`, `FixedGate(allowed: set)` y `LicenseDenied(module)`. Además, `MappingProfile.errors(gate=AllowAllGate())` y `warnings(gate=...)`: con `advanced_routing` permitido, un código de canal repetido (distinto del índice) pasa a la advertencia "Canal X: el sensor CCCC alimenta varias curvas."

- [ ] Pruebas:
  - `AllowAllGate().allows(Module.SERIAL)`
  - `FixedGate({Module.CORE}).allows(Module.SERIAL) is False`
  - Con código repetido: lista de errores vacía y una advertencia con la puerta por omisión; un error con `FixedGate({Module.CORE})`.
  - El código igual al del índice sigue siendo error.
- [ ] Implementar, correr `tests/unit` y hacer commit.

### Tarea 3: Dominio del asistente

**Archivos:** crear `features/channel_mapping/domain/wizard.py`; prueba en `tests/unit/test_wizard.py`.

**Consume:** `WITS0_CATALOG`, `SERVICE_PROFILES`, `conversion`, `MappingProfile` y `ChannelMapping`.

**Produce:**
- `Candidate` (dataclass): `code`, `mnemonic`, `source_unit`, `unit`, `description`, `live: Optional[str]`, `selected: bool`, `calibration: float = 0`, `mapped: bool = False`.
- `from_template(service) -> List[Candidate]`.
- `from_live(frame: Dict[str,str]) -> List[Candidate]`: ordenado por código; los desconocidos llevan el mnemónico vacío.
- `from_catalog() -> List[Candidate]`: no seleccionados.
- `mark_mapped(cands, profile)`.
- `status(c, cands, index_code, gate) -> Tuple[str, str]`: el primer elemento es `ok`, `warn` o `error`.
- `factor_offset(c) -> Tuple[float, float]`.
- `apply(cands, index: MappingProfile, target: Optional[MappingProfile]) -> MappingProfile`.

**Pruebas:**
- `from_live({"0110":"2012","0199":"17"})`: 0110 sale como DMEA con el valor en vivo "2012"; 0199 sale con el mnemónico vacío.
- `status` de 0199 sin mnemónico es `error`.
- psi → kPa da (6.894757, 0); con calibración 10: offset ≈ 68.94757.
- Unidad no convertible: `status` es `error` ("no se puede convertir").
- `apply` sobre un objetivo con 0113 ya mapeado no duplica 0113.
- Valor en vivo no numérico: `status` no falla.

- [ ] Escribir las pruebas, verificar que fallan, implementar, verificar que pasan y hacer commit.

### Tarea 4: Última trama por fuente

**Archivos:** modificar `features/wits0_ingestion/presentation/controller.py`; prueba en `tests/unit/test_pipeline.py` o la prueba del controlador existente.

**Produce:** `Wits0Controller.last_frame(name) -> Dict[str,str]`, que se actualiza al emitir `frame`, y `frame_sources() -> List[str]`.

- [ ] Prueba, implementación y commit.

### Tarea 5: Diálogo del asistente y botón en Mapeo

**Archivos:** crear `features/channel_mapping/presentation/mapping_wizard.py`; modificar `mapping_panel.py` y `ui/styles/theme.py` (estilo `StepChip`); prueba en `tests/ui/test_mapping_wizard.py`.

**Consume:** las tareas 1 a 4.

**Produce:** `MappingWizard(controller, current: Optional[MappingProfile], gate)` con `result() -> MappingProfile`. El panel agrega el botón `wizard_btn` "Asistente…", carga el resultado en el editor y lo deja sin guardar (`is_dirty()` es True).

**Pruebas:**
- Plantilla "Depth_RN" → siguiente → Aplicar habilitado → `result()` con índice DMEA.
- Origen en vivo con 0199 → Aplicar deshabilitado hasta escribir el mnemónico.
- Puerta sin `uom_conversion` → el combo de unidad destino deshabilitado, con un tooltip que nombra el módulo.
- Panel: tras aceptar el asistente, el perfil aparece en edición y `is_dirty()`.

- [ ] Escribir las pruebas, implementar, renderizar capturas a 1280/1024 en oscuro/claro y a 14 pt, y hacer commit.

### Tarea 6: Puntos de licencia restantes

**Archivos:** modificar `sources_panel.py` (transporte serie: `serial`), `witsml_panel.py` (nueva trayectoria: `trajectory`), `audit_panel.py` (exportar: `reporting`) y `main.py` (una sola puerta compartida); prueba en `tests/ui/test_license_gates.py`.

- [ ] Con `FixedGate({Module.CORE})`, cada control queda deshabilitado con un tooltip "Requiere el módulo …"; con la puerta por omisión, habilitado. Hacer commit.

### Tarea 7: Verificación final

- [ ] Suite completa en vivo con XSD, documentación (`docs/wits0-y-mapeo.md`, sección del asistente; `docs/licencias.md`), push.
