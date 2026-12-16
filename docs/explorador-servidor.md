# Explorador del Servidor WMLS

La sección «Servidor WMLS» se usa como un explorador de archivos del DataStore. Los pozos, los wellbores y los grupos Logs, Trayectorias y MudLogs son carpetas; los logs, trayectorias y mudLogs son los archivos.

Diseño: `docs/superpowers/specs/2026-12-16-explorador-servidor-design.md`.

## La página

- **Barra de navegación**, debajo de las acciones:
  - Atrás (Alt+←), Adelante (Alt+→) y Arriba (Retroceso);
  - la ruta, por ejemplo «Servidor › Akal 7 › Agujero principal › Logs»: cada tramo es un botón que lleva a esa carpeta, y el último, donde estás, queda deshabilitado;
  - un filtro de la carpeta actual que busca por nombre o por UID;
  - «Detalle», que muestra u oculta el panel de resumen y XML para dar más ancho a la tabla.
- **Tres paneles:**
  1. el árbol de siempre; elegir algo en él abre su carpeta;
  2. el contenido de la carpeta, con las columnas Nombre, Tipo, UID, Rango y Último cambio. Los objetos que siguen creciendo (`objectGrowing`) llevan «●» en el rango. Los nombres largos se recortan al centro y se ven completos en el tooltip;
  3. el detalle (Resumen y XML) del objeto elegido, sea en el árbol o en la carpeta.
- **Doble clic** entra en una carpeta, o muestra el detalle si es un objeto.
- **Clic derecho**, en el árbol o en la tabla, abre un menú con las acciones del tipo elegido:
  - Abrir;
  - Nuevo (lo que se puede crear ahí);
  - Agregar datos…;
  - Editar…;
  - Descargar datos… (CSV);
  - Guardar XML…;
  - Copiar UID y Copiar ruta;
  - Borrar datos… y Borrar….
- **Estados de la carpeta:**
  - «Cargando…» mientras responde el servidor;
  - una carpeta vacía dice qué falta e invita a usar «Nuevo»;
  - después de guardar o borrar, la carpeta se vuelve a cargar.

## Cómo se consulta

- Cada carpeta se pide con `returnElements=requested`, con solo los elementos que muestra la tabla: nombre, nombres del padre, rango de índices, `objectGrowing` y `dTimLastChange`.
- Si el servidor rechaza esa consulta, se repite con `id-only` y la tabla muestra solo nombres y UID.
- Verificado en vivo contra el DataStore 1.0.3 para pozos, wellbores y logs. Trayectorias y mudLogs, cuando no hay ninguno, devuelven el plural vacío.

## Descargar datos

«Descargar datos…» guarda un CSV con los datos del objeto elegido:
- **Log:** una fila con los mnemónicos, una con las unidades y después los datos. Se lee por partes, según los límites de GetCap.
- **Trayectoria y mudLog:** una fila por estación o por intervalo, con su UID.

Al terminar aparece «Descargado: N filas en …».

## Pruebas

- `tests/unit/test_explorer.py`: consultas, lectura de carpetas, historial y ruta.
- `tests/ui/test_server_explorer.py`: navegación, filtro, menú contextual, copiar, descargar y recarga.
- `tests/integration/test_live_explorer.py`: prueba en vivo. Crea objetos SWC-TEST, recorre las carpetas, descarga el log y los borra al terminar. Requiere `WMLS_URL`, `WMLS_USER`, `WMLS_PASS` y `WMLS_ALLOW_WRITES=1`.
