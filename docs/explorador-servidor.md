# Explorador del Servidor WMLS

La sección «Servidor WMLS» se usa como un explorador de archivos del DataStore. Los pozos, los wellbores y los grupos Logs, Trayectorias y MudLogs son carpetas; los logs, trayectorias y mudLogs son los archivos.

Diseño: `docs/superpowers/specs/2026-12-16-explorador-servidor-design.md`.

## La página

- **Conexión plegada:** una vez conectado, la fila de conexión se reduce a «cuenta @ servidor · versión». El botón del enchufe la despliega para desconectar o cambiar de cuenta.
- **Fila de navegación:** Atrás (Alt+←), Adelante (Alt+→), Arriba (Retroceso), la ruta, el filtro y Actualizar (F5).
  - Cada tramo de la ruta lleva a esa carpeta; el último, donde estás, va en negritas.
  - Cada «›» de la ruta despliega las carpetas de ese nivel (los pozos del servidor, los wellbores del pozo…) para saltar a otra sin subir; la carpeta por la que pasa la ruta va resaltada. Un «›» al final despliega las subcarpetas de donde estás. Un nivel que aún no se leyó muestra «Cargando…» y se llena al llegar.
- **Fila de acciones:** Nuevo, Ver, Agregar datos, Editar y Descargar con íconos; el botón del detalle; al final Borrar datos… y Borrar, que conservan su texto.
- **Paneles** (sin árbol desde el 18-dic-2026):
  1. el contenido de la carpeta: Nombre con ícono por tipo, Tipo y Rango («●» si crece). El UID y el último cambio van en el tooltip de la fila. Debajo, «N elementos · actualizado HH:MM:SS»;
  2. el detalle, con las pestañas Vista (ver `docs/visor-de-objetos.md`), Resumen y XML.
- **Doble clic:** sobre una carpeta entra en ella; sobre un log, trayectoria o mudLog lo abre en la Vista.
- **Clic derecho:** en la tabla abre las acciones del tipo elegido.
- **Actualizar sin parpadeo:** F5, guardar y borrar vuelven a leer la carpeta sin vaciarla: se conservan la fila elegida (por su UID, aunque cambie de posición), el desplazamiento y la Vista; el detalle también se vuelve a leer. Mientras tanto la línea de estado dice «Actualizando…». Si la fila elegida ya no existe, el detalle queda vacío. Lo que se crea desde Transmisión aparece en la carpeta actual.
- **Estados:** «Cargando…» al entrar en otra carpeta; carpeta vacía con invitación a «Nuevo» (en el servidor: «no tiene pozos visibles para esta cuenta»); desconectado, la indicación de conectarse.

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
- `tests/ui/test_explorer_refresh.py`: sin árbol, actualizar conservando selección y desplazamiento, objeto borrado, cambios desde Transmisión y desplegables de la ruta (incluido un nivel no leído).
- `tests/integration/test_live_explorer.py`: prueba en vivo. Crea objetos SWC-TEST, recorre las carpetas, descarga el log y los borra al terminar. Requiere `WMLS_URL`, `WMLS_USER`, `WMLS_PASS` y `WMLS_ALLOW_WRITES=1`.

## Servidores del catálogo (18-dic-2026)

La fila de conexión empieza con **Servidor**: «Otro servidor (escribir)» o uno de los servidores de destino de Configuración. Al elegir uno del catálogo se ocultan la URL y el usuario (se editan en Configuración), y si tiene la contraseña guardada basta con pulsar Conectar; la contraseña escrita, si la hay, manda. Al abrir la app se preselecciona el servidor del catálogo que coincide con la última conexión. Conectado, la línea plegada empieza con el nombre del servidor.

## La Vista sigue a lo que existe

La Vista deja de mostrar (y de seguir) un objeto cuando:
- se borra desde el explorador, o se borra su wellbore o su pozo: «… se borró del servidor»;
- al actualizar la carpeta ya no está (se borró en otro equipo): «… ya no está en el servidor»;
- el servidor responde que no existe al volver a leerlo (Seguir): «… ya no existe en el servidor», y Seguir se apaga;
- se navega a otra carpeta: vuelve a «Elige un log, trayectoria o mudLog».
