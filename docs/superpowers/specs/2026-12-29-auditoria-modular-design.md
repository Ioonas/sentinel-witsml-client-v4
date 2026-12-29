# Auditoría modular del cliente v4 · diseño

**Fecha:** 2026-12-29
**Estado:** Pendiente de aprobación
**Enfoque elegido:** B (módulo por módulo, con aprobación al cierre de cada lote)

## Intención y motivo

El cliente v4 ya pasó por auditorías parciales: el asistente de mapeo (15 hallazgos, cerrados) y la visual (12 hallazgos, cerrados). Falta revisar los módulos restantes de punta a punta: qué hace cada uno, cómo se ve, cómo responde y qué tan sano está su código. El objetivo es que el operador pueda confiar en cada pantalla y que el código sea fácil de mantener antes de la verificación en Windows.

## Metas

1. Recorrer cada módulo en orden: Transmisión, Auditoría, Servidor WMLS, Configuración, interfaz transversal, funciones, y código mejorable.
2. Por cada hallazgo: una prueba que lo demuestra (en rojo) antes de corregirlo (en verde).
3. Al cierre de cada lote: capturas antes y después, suite completa en verde, entrada de Notion y aprobación del responsable antes del siguiente lote.
4. Clasificar cada hallazgo por gravedad: **A** bloquea la tarea o puede causar un dato incorrecto; **B** confunde o hace perder tiempo; **C** cosmético.

## No metas

- No cambiar el modelo de datos ni los formatos de archivo (perfiles, auditoría, cola, layout.json) salvo que un hallazgo de gravedad A lo exija, y entonces con aprobación explícita.
- No rediseñar secciones ya aprobadas (P-01 a P-15) sin una razón nueva.
- No incluir la página **Sistema**: depende del trabajo de licencias (SLA) y queda al final, fuera de este diseño.
- No verificar en Windows: esa verificación sigue en manos del responsable del proyecto (P-04, P-15).

## Anti-metas

- Una auditoría que solo cambie colores o espacios sin probar comportamiento no cuenta como terminada.
- Un hallazgo corregido sin prueba que falle antes no cuenta como cerrado.

## Restricciones

- **Sin llamadas reales al servidor WMLS.** Las pruebas de funciones usan servidores simulados fuera del repositorio, como en las sesiones anteriores. Las credenciales siguen las reglas del proyecto: solo la cuenta de prueba, nunca en el repositorio ni en memoria.
- **Sin commit ni push** hasta que el responsable lo pida explícitamente, lote por lote.
- Las capturas y los scripts de observación viven fuera del repositorio (`/tmp/auditoria_visual/`).
- Se respetan los patrones existentes: `ui/styles`, `ui/fit.py`, `ui/tables.py`, `ui/empty_state.py`, y el registro de comandos en `ui/commands.py`.
- Cada lote mantiene la suite completa en verde antes de cerrarse.

## Lotes

Cada lote sigue el mismo proceso: **observar → hallazgos → pruebas en rojo → corrección → suite completa → capturas antes/después → entrada en Notion → aprobación**.

| Lote | Alcance | Qué se revisa |
| --- | --- | --- |
| L1 | Transmisión | Pantalla principal, tabla de canales (columnas, anchos, «Tendencia»), destinos, botones Iniciar/Detener, cola y su estado, flujo de selección de canales |
| L2 | Auditoría | Filtros (combo cortado a 1920), ruta temporal en el subtítulo, detalle, exportación, carga con muchas filas |
| L3 | Servidor WMLS | Barra superior, navegación, explorador, estados vacíos, acciones de borrado, comportamiento con servidor caído (simulado) |
| L4 | Configuración | Largo de la página, campos estirados, rutas temporales mostradas, tabla de servidores, cola y grabación |
| L5 | Interfaz transversal | Barra de menús, barra de estado, diálogos (fuente, destino, unidad, servidor, contraseña, confirmación), atajos, paleta de comandos |
| L6 | Funciones | Flujos de punta a punta con servidores simulados: recibir por TCP/UDP/serie, mapear, transmitir, reintentar, exportar |
| L7 | Código mejorable | Complejidad, duplicación y código muerto con herramientas estáticas; se propone un plan por hallazgo, sin cambios masivos |

## Criterios de aceptación por lote

- Cada hallazgo tiene ID, módulo, gravedad, evidencia (captura o prueba) y corrección propuesta.
- Cada hallazgo A o B corregido tiene una prueba que falla antes y pasa después.
- La suite completa pasa (976 pruebas en verde al cierre del lote anterior; el recuento sube con cada prueba nueva).
- Hay capturas antes y después en 1280×720 y 1920×1080, oscuro y claro.
- El lote tiene una entrada en Notion con el mismo formato de P-01 a P-15.
- El responsable aprueba el cierre antes de empezar el siguiente lote.

## Pruebas

- Unitarias para la lógica de cada hallazgo.
- De interfaz (`tests/ui/`) para comportamiento visible: tamaños, textos, estados vacíos, tooltips, orden de columnas.
- Matriz de diseño: extender `tests/ui/test_design_matrix.py` a Transmisión, Auditoría, Servidor y Configuración cuando el lote lo necesite.
- Integración con servidores simulados para L6.

## Riesgos

- Un cambio visual puede romper una prueba de tamaño en otra pantalla. Se corrige con la suite completa, no con ajustes locales.
- La auditoría estática (L7) puede proponer cambios grandes. Se acota a hallazgos que tengan prueba y aprobación.
- Algunos efectos solo se ven en Windows (DPI, serie real). Se marcan como pendientes, no como verificados.

## Decisiones tomadas

- **D1 (aprobada):** módulo por módulo con aprobación en cada lote. *Justificación:* es el ritmo de los lotes anteriores y permite parar a tiempo.
- **D2 (mía):** gravedad A/B/C como criterio único de prioridad. *Justificación:* ordena el trabajo sin discutir cada hallazgo.
- **D3 (mía):** capturas y scripts fuera del repositorio. *Justificación:* no ensucian el historial; el código de prueba sí va al repositorio.

## Preguntas abiertas

- Ninguna que cambie la construcción. Si el responsable prefiere otro orden de lotes, se ajusta antes del plan.
