# Fase 4: exportar e importar perfiles, migrar desde el cliente anterior y tendencia por canal

**Estado:** Aprobada (Jhon, 14-dic-2026, «inicia la fase 4», sobre la propuesta del orden de fases). Origen: «Herramientas y archivos» del panel de mapeo y las micrográficas de la tabla de canales del cliente anterior (`file_mapping_storage.py`, `sparkline_delegate.py`, `config/database.py`).

## Intención

- Llevar perfiles de mapeo de un equipo a otro, por ejemplo de oficina a campo, o compartirlos entre equipos.
- Pasar a v4 lo que ya está configurado en el cliente anterior sin volver a capturarlo.
- Ver de un vistazo si cada canal se mueve, se congela o salta.

## Objetivos

- **Exportar** uno o todos los perfiles a JSON v4, con formato versionado y sin datos sensibles.
- **Importar:**
  - JSON v4;
  - archivos del cliente anterior (JSON «2.0» y CSV con `channel, source_channel, mnemonic, uom, description, index_role, offset`);
  - su base `sentinel_store.db` completa: cada pestaña de cada conexión pasa a un perfil, y cada conexión a una fuente en solo monitoreo.
- **Resumen antes de aplicar:** qué perfiles y fuentes entran, conflictos de nombre (se renombran con «(importado)»), problemas por perfil (los errores de `MappingProfile.errors()`) y notas de conversión.
- **Conversión de los mapeos anteriores:**
  - re-enrutamiento: `source_channel` es el código que se lee;
  - `offset` es el desplazamiento;
  - las unidades se pasan al diccionario WITSML (alias comunes: `psi`, `ft/hr`, `unitless` → `Euc`…);
  - el rol de índice define el índice del perfil;
  - sin índice, se propone DMEA (0110) si existe y se avisa.
- **Tendencia:** en «Última trama» del panel de Fuentes, una columna con la micrográfica de los últimos 60 valores de cada código, con mínimo y máximo en el tooltip.

## No objetivos

- Migrar servidores WITSML, credenciales o auditoría del cliente anterior. Las credenciales iban cifradas con otro esquema; el operador las vuelve a capturar en los destinos.
- Sincronizar perfiles entre equipos de forma automática.

## Antiobjetivos

- Sobrescribir un perfil o una fuente existentes sin avisar.
- Importar a medias: o entra lo que el resumen mostró, o nada.
- Escribir en la base del cliente anterior: se abre solo para lectura.

## Enfoques considerados

1. **Dominio puro de conversión e importación (`profile_io.py`), adaptador de lectura de archivos y SQLite en solo lectura, y un diálogo de resumen (elegido).**
2. **Importar directo a la configuración sin resumen.** Más rápido, pero los perfiles del cliente anterior suelen traer unidades y roles de índice por revisar.
3. **Copiar `sentinel_store.db` y leerla en vivo.** Acopla v4 a un esquema que no controla.

## Diseño

- **`features/channel_mapping/domain/profile_io.py`:**
  - `export_profiles(profiles) -> dict` e `import_v4(data) -> ImportResult`.
  - `legacy_profile(name, rows) -> (MappingProfile, notes)`, con `rows` en el formato del cliente anterior.
  - `ImportResult(profiles, sources, notes)` y `plan_import(result, existing_profiles, existing_sources) -> ImportPlan` (renombres y problemas).
- **`features/channel_mapping/adapters/profile_files.py`:** `read_profiles(path) -> ImportResult` para .json (v4 o 2.0), .csv y .db (SQLite con `mode=ro`).
- **`MappingPanel`:**
  - botón «Exportar…» (perfil seleccionado o todos);
  - botón «Importar…» con el diálogo `ImportDialog` (resumen, casillas por perfil y fuente, Importar o Cancelar);
  - lo importado se guarda de una vez.
- **`SourcesPanel`:** la tabla de última trama tiene la columna «Tendencia» con `SparklineDelegate`; el historial se guarda por fuente y código (60 valores) en el panel.

## Lo que queda al constructor

Textos, el orden de columnas del resumen y el tamaño de la micrográfica, dentro del estilo Industrial Slate.
