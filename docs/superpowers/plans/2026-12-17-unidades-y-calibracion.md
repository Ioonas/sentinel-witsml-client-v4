# Unidades, calibración y bloqueo — plan de implementación

**Goal:** «Llega en → Se envía en → offset» por canal solo entre unidades compatibles, migración que no cambia lo que se envía y perfiles bloqueados mientras transmiten.
**Spec:** `docs/superpowers/specs/2026-12-17-unidades-y-calibracion-design.md`
**Ejecución:** nativa y con TDD.

## Restricciones globales
- **Nulo:** una conversión imposible se envía vacía, nunca el valor crudo.
- **Perfiles guardados:** se cargan y transmiten idéntico (prueba de equivalencia).
- **Textos:** en español; cada botón de solo icono lleva tooltip.

## Tareas
1. **conversion.py:** `convert`, `can_convert`, `relation`, `sources_for`, `compatible` (misma base SI y misma magnitud; sin recíprocas).
   - Pruebas: min/m→m/h (2 min/m = 30 m/h), 0 → None, relación de texto, kdaN como origen.
2. **mapping.py:** `ChannelMapping.source_unit`, `sent_value()`, `build_row` con la nueva regla, errores de conversión y licencia, aviso de factor heredado, `migrate_channel`/`migrate_profile`.
   - Pruebas: kPa→psi + offset, factor 6.894757 → psi→kPa, factor 2 sin equivalente se conserva y avisa.
3. **Carga e importación:** `config_store._profile` y `profile_io` migran al cargar. La importación del viejo usa la unidad del catálogo del código físico y el offset × pendiente.
4. **Re-enrutamiento:** `routed` sustituye `source_unit`. `route_problems` y RouteDialog usan `can_convert`/`sources_for`.
5. **Asistente:** `preview`/`status`/`apply` con la nueva regla. Se quita `factor_offset` y se usa `sent`.
6. **Controlador:** `profile_locked_by`, guardas en `put_profile`, `delete_profile` y `set_profile`.
7. **UI Mapeo:** columnas nuevas con sus delegados, `UnitDialog`, franja de bloqueo y solo lectura.
8. **UI Transmisión:** selector de perfil deshabilitado al recibir.
9. **Cierre:** renders (oscuro, claro, letra grande, 1280×720), suite completa, docs (`docs/mapeo-de-canales.md`), Notion, push.

## Review Focus
- Perfil viejo con factor y offset: transmite el mismo número antes y después.
- ROP 0 min/m: nulo, no infinito.
- Ruta con unidad de origen y canal con offset: el offset se conserva.
- Iniciar la transmisión con el editor sucio: Guardar queda deshabilitado.
- Perfil sin licencia UOM_CONVERSION: error claro.
