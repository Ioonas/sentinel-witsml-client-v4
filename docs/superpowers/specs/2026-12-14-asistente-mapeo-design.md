# Asistente de mapeo de canales y preparación de módulos de licencia

**Estado:** Aprobada (diseño aprobado por Jhon el 14 de diciembre de 2026) · Origen: asistente del cliente anterior (`mapping_wizard_dialog.py`).

## Intención

Dejar listo el perfil de mapeo WITS0 → log WITSML de un equipo nuevo en minutos y sin errores que aparezcan después en el servidor. Se recupera el flujo guiado del cliente anterior y se corrigen sus defectos. De paso, el cliente queda preparado para la fase SLA: las funciones que pertenecen a un módulo de licencia preguntan a una «puerta» que, por ahora, permite todo.

## Objetivos

- Asistente de 3 pasos: **Origen → Canales → Revisión**, que crea un perfil nuevo o agrega canales al perfil abierto.
- Tres orígenes de canales: plantilla de servicio, lo que llega en vivo de una fuente (con su valor actual) y el catálogo WITS0 completo.
- El índice del log siempre a la vista en el paso 2; se elige una vez (profundidad o tiempo).
- Conversión de unidad con factor calculado desde el diccionario oficial (`witsmlUnitDict.xml`), incluida la temperatura (con desplazamiento).
- Estado por fila (✓ correcto, ⚠ revisar, ✗ bloquea) y, en la revisión, hallazgos agrupados que llevan a la fila que los causa.
- Puerta de licencias con los identificadores del ecosistema (`core`, `serial`, `multi_server`, `trajectory`, `reporting`, `uom_conversion`, `advanced_routing`), conectada a sus puntos de uso.

## No objetivos

- Integrar el SLA (activación, lease, validación de firma): se hace al final.
- Varias salidas por fuente WITS0 (sigue pendiente de decisión).
- Re-enrutamiento como concepto aparte: en v4 el código WITS0 de la fila ya es el sensor del que se lee.

## Antiobjetivos

- Advertencias que siempre aparecen (el cliente anterior avisaba «sin índice de profundidad» y «sin índice de tiempo» a la vez).
- Que el asistente guarde un perfil que el panel de Mapeo después marque como inválido: comparten las mismas reglas.
- Bloquear algo hoy por licencia: la puerta por omisión lo permite todo.

## Restricciones

- Python 3.14, PySide6, arquitectura hexagonal por feature, TDD, estilos Industrial Slate (`ui/styles`).
- Reglas de perfil de `MappingProfile.errors()`/`warnings()` (Store API §8.2 para unidades de curva).
- Fórmula de fila existente: `valor × factor + desplazamiento`.

## Enfoques considerados

1. **Asistente modal de 3 pasos sobre el dominio actual (elegido).** Reutiliza `MappingProfile`, catálogo, plantillas y reglas; el diálogo solo arma un perfil y lo entrega al panel. Coste moderado y una sola fuente de verdad.
2. **Portar el diálogo anterior.** 1,500 líneas, con dependencias de tema, iconos y licencias del cliente anterior; arrastra los defectos conocidos.
3. **Tabla editable con acciones «Agregar desde…» en el panel.** Menos código, pero pierde la guía paso a paso que pidió el usuario.

## Diseño

### Dominio (`features/channel_mapping/domain`)

- `conversion.py`: carga los factores de conversión del diccionario y ofrece `conversion(desde, hacia) -> (a, b) | None`, con `y = a·x + b`, solo entre unidades de la misma magnitud. Los datos se generan una vez a `witsml_conversions.json` desde `ancillary/witsmlUnitDict.xml`: `Factor`, `Fraction` y `Formula` con `D = 0`.
- `wizard.py`, que contiene:
  - `Candidate`: código, mnemónico, unidad de origen, unidad destino, descripción, valor en vivo opcional, seleccionado y desplazamiento de calibración en unidad de origen.
  - `candidates_from_template`, `candidates_from_live(frame)` y `candidates_from_catalog()`. Los códigos desconocidos llevan el mnemónico vacío.
  - `row_status(...)`: ✓, ⚠ o ✗ con el motivo.
  - `build_profile(...)` / `merge_into(profile, ...)`: calculan factor y desplazamiento como `a·(x + calibración) + b`.
- Cambio de regla: que un mismo código alimente varias curvas pasa de error a **advertencia** («un sensor alimenta varias curvas»). La regla queda ligada al módulo `advanced_routing`: si la puerta no lo permite, vuelve a ser error.

### Licencias (`shared/licensing.py`)

- `Module` (enum con los 7 identificadores), `MODULE_LABELS`, el protocolo `LicenseGate.allows(module) -> bool`, `AllowAllGate` (la puerta por omisión) y `LicenseDenied`.
- Puntos de uso:
  - Conversión automática en el asistente: `uom_conversion`.
  - Sensor compartido: `advanced_routing`.
  - Transporte serie: `serial`.
  - Crear trayectoria: `trajectory`.
  - Exportar auditoría: `reporting`.
- Si la puerta niega un módulo, la función se deshabilita con un tooltip que nombra el módulo. No se oculta.

### Presentación

- `MappingWizard` (QDialog) con un indicador de pasos y un QStackedWidget.
  1. **Origen.** Destino: «Perfil nuevo» o «Agregar al perfil abierto». Origen: plantilla (combo), «En vivo» (combo con las fuentes que tienen tramas recibidas) o catálogo.
  2. **Canales.** Arriba, el índice: tipo, código, mnemónico y unidad, o la fuente de tiempo. Debajo: búsqueda, «Ocultar ya mapeados», «Seleccionar todo» y la tabla con las columnas ☑, Código, Mnemónico, Unidad origen, Valor en vivo, Unidad destino (combo de la misma magnitud), Factor y Estado.
  3. **Revisión.** Errores, advertencias y un resumen de lo que se agrega o cambia. Al hacer clic en un hallazgo se vuelve a la fila. El botón Aplicar está deshabilitado mientras haya errores.
- `Wits0Controller` guarda la última trama por fuente (`last_frame(name)`).
- El panel de Mapeo agrega el botón «Asistente…» y pone el resultado en edición sin guardar; el usuario guarda como siempre.

## Lo que queda al constructor

Textos finales, tamaños del diálogo y el orden exacto de las columnas, dentro del estilo Industrial Slate.
