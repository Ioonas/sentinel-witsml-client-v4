# Explorador del Servidor WMLS

La sección «Servidor WMLS» se usa como un explorador de archivos del DataStore. Los pozos, los wellbores y los grupos Logs, Trayectorias y MudLogs son carpetas; los logs, trayectorias y mudLogs son los archivos.

Diseño: `docs/superpowers/specs/2026-12-16-explorador-servidor-design.md`.

## La página

- **Conexión plegada:** una vez conectado, la fila de conexión se reduce a «cuenta @ servidor · versión». El botón del enchufe la despliega para desconectar o cambiar de cuenta.
- **Una sola barra:**
  - a la izquierda, Atrás (Alt+←), Adelante (Alt+→), Arriba (Retroceso) y la ruta; cada tramo de la ruta lleva a esa carpeta y el último, donde estás, va en negritas;
  - después, Nuevo, Actualizar (F5), Ver, Agregar datos, Editar y Descargar, con íconos;
  - luego el filtro y los botones para mostrar el árbol y el detalle;
  - al final, Borrar datos… y Borrar, que conservan su texto.
- **Paneles:**
  1. el árbol, oculto por defecto (el botón lo muestra y la app recuerda la elección);
  2. el contenido de la carpeta: Nombre con ícono por tipo, Tipo y Rango («●» si crece). El UID y el último cambio van en el tooltip de la fila;
  3. el detalle, con las pestañas Vista (ver `docs/visor-de-objetos.md`), Resumen y XML.
- **Doble clic:** sobre una carpeta entra en ella; sobre un log, trayectoria o mudLog lo abre en la Vista.
- **Clic derecho:** en el árbol o en la tabla abre las acciones del tipo elegido.
- **Estados:** «Cargando…»; carpeta vacía con invitación a «Nuevo»; desconectado, la indicación de conectarse; después de guardar o borrar, la carpeta se recarga.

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
