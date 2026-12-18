# Nulos y correcciones de la operación: plan

**Spec:** `docs/superpowers/specs/2026-12-17-nulos-y-operacion-design.md`. Ejecución nativa, con TDD por tarea.

1. **Nulos:** `wits_value`, `build_row`, `nullValue` en `log_xml` y `log_add_curves_xml`, «Solo con datos», tendencias y el diálogo. Pruebas de dominio y de esquema XSD.
2. **Índice por tiempo:** `index_mnemonic_for` en el asistente y en Mapeo, y el aviso en el perfil.
3. **Auditoría:** `AuthRejected` y `AuthAccepted`, una entrada por cambio de estado.
4. **Unidades propias por destino:**
   - `Destination.units`, `for_destination` y `convert_rows`;
   - la revisión del log en `prepare` (`unit_check`);
   - el diagnóstico -452 y `use_log_units` (convierte los segmentos de la cola);
   - el editor del destino.
5. **Lo demás:**
   - `SharedTransports`;
   - rango válido (dominio, `FeederStats.out_of_range` y diálogo);
   - «N · M sin enviar» y `RowsNotSent` al detener;
   - filas con error marcadas;
   - valor en vivo de cualquier fuente.
6. **Verificación:** la operación simulada de nuevo, renders y la suite completa.
