# Perfiles: exportar, importar, migrar y tendencia. Plan de implementación

> **Para agentes:** usar superpowers:executing-plans. Los pasos usan casillas (`- [ ]`).

**Objetivo:** exportar e importar perfiles, migrar desde el cliente anterior (archivos y `sentinel_store.db`) y mostrar la tendencia por código en Fuentes.

**Arquitectura:** dominio puro (`profile_io.py`), un adaptador de archivos y SQLite de solo lectura (`profile_files.py`), un diálogo de resumen en el panel de Mapeo y un delegado de micrográfica en Fuentes.

**Tecnología:** Python 3.14 (json, csv, sqlite3), PySide6, pytest.

**Diseño:** `docs/superpowers/specs/2026-12-14-perfiles-migracion-design.md`

## Restricciones globales

- Formato de exportación: `{"format": "sentinel-witsml-client-v4/mapping-profiles", "version": 1, "profiles": [...]}`.
- Formato del cliente anterior: JSON `{"version": "2.0", "tab_name", "channels": [...]}`, CSV con cabecera `channel, source_channel, mnemonic, uom, description, index_role, offset`, y la base SQLite con las tablas `wits0_connections`, `connection_tabs` y `channel_mappings`.
- Tipos de conexión del cliente anterior: `TCP/IP Cliente`, `TCP/IP Servidor`, `UDP Datagrama`, `Serial RS-232`.
- Los nombres en conflicto se renombran con « (importado)», « (importado 2)», etc.
- La base del cliente anterior se abre con `file:…?mode=ro`.

## Foco de revisión

1. Archivo JSON de otra aplicación o dañado: error claro, nada importado. La prueba está en la tarea 2.
2. Mapeo del cliente anterior con el mismo código en dos pestañas: perfiles separados. La prueba está en la tarea 2.
3. Unidad del cliente anterior fuera del diccionario (`psi`, `ft/hr`): se convierte por alias o queda con aviso, nunca falla. La prueba está en la tarea 1.
4. Importar dos veces el mismo archivo: los nombres no chocan. La prueba está en la tarea 1.
5. Valor no numérico en la tendencia: se ignora. La prueba está en la tarea 4.

### Tarea 1: Dominio de importación y exportación

**Archivos:** `features/channel_mapping/domain/profile_io.py` y `tests/unit/test_profile_io.py`.

**Pruebas:**
- Ida y vuelta v4 (la exportación y la importación dan perfiles iguales).
- Perfil del cliente anterior:
  - el re-enrutamiento usa el código fuente;
  - el `offset` pasa a desplazamiento;
  - `psi` se queda como `psi` (es válido) y `unitless` pasa a `Euc`;
  - el índice de profundidad sale del rol.
- Sin rol de índice: se propone 0110/DMEA con una nota.
- `plan_import` renombra los conflictos y lista los errores por perfil.

### Tarea 2: Lectura de archivos y base SQLite

**Archivos:** `features/channel_mapping/adapters/profile_files.py` y `tests/unit/test_profile_files.py` (crea la base de prueba con sqlite3).

**Pruebas:**
- JSON 2.0.
- CSV.
- Base con dos conexiones y tres pestañas: tres perfiles («Conexión · Pestaña») y dos fuentes en solo monitoreo con el transporte convertido.
- Archivo inválido: `ProfileFileError`.
- Solo lectura: la base no cambia (misma suma de verificación).

### Tarea 3: Exportar e importar en el panel de Mapeo

**Archivos:** `mapping_panel.py`, `features/channel_mapping/presentation/import_dialog.py` y `tests/ui/test_profile_import.py`.

**Pruebas:**
- Exportar el seleccionado o todos escribe el JSON v4.
- El diálogo de importación lista perfiles y fuentes con su estado.
- Desmarcar uno lo excluye.
- Importar guarda y el panel lo muestra.

### Tarea 4: Tendencia en Fuentes

**Archivos:** `sources_panel.py`, `features/wits0_ingestion/presentation/sparkline.py` y `tests/ui/test_sparkline.py`.

**Pruebas:**
- El historial guarda como máximo 60 valores por código.
- Un texto no numérico se ignora.
- El delegado pinta sin fallar con 0, 1 o 60 valores.
- El tooltip muestra el mínimo y el máximo.

### Tarea 5: Verificación

- [ ] Suite completa en vivo, capturas, documentación, Notion y push.
