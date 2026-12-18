# Explorador WITSML sin árbol, actualización sin parpadeo y ruta con desplegables

Fecha: 2026-12-18 · Estado: aprobado (respuestas del usuario en el chat)

## Intención

El explorador cargaba un árbol a la izquierda en paralelo con la carpeta. Actualizar (F5) y cada alta o borrado
vaciaban el árbol y la tabla, mostraban «Cargando…», perdían la selección y el desplazamiento y pedían todo
otra vez. El usuario pidió quitar el árbol, mejorar la actualización y las herramientas de navegación, y probarlas.

## Decisiones del usuario

- **Actualización sin parpadeo:** F5, guardar y borrar actualizan la carpeta en su lugar. Se conservan la fila
  elegida (por su clave, no por su posición), el desplazamiento y lo que está en Vista.
- **Ruta con desplegables:** cada «›» de la ruta despliega las carpetas de ese nivel para saltar sin subir.
  Un «›» al final despliega las subcarpetas de donde estás.
- **Pruebas:** automáticas y con DataStore simulado ahora; la prueba en vivo cuando haya `WMLS_PASS`.
- No se piden: actualización automática, historial en Atrás/Adelante, «Ir a…» ni más atajos.

## Enfoques

1. **Caché de carpetas en el panel (elegido):** cada carpeta leída se guarda (`key → filas`). La tabla se
   rehace con las filas nuevas y se restaura la selección por clave. Los desplegables usan la caché y, si una
   carpeta no se ha leído, la piden y se llenan al llegar.
2. Modelo Qt propio con cambios fila por fila: más fino, pero mucho más código para tablas de decenas de filas.
3. Mantener el árbol oculto como fuente de datos: deja la lógica duplicada que motivó el pedido.

## Diseño

- Se quitan el árbol, su botón y su preferencia. `reload_node(key)` (lo usa Transmisión al crear un pozo,
  wellbore o log) olvida esa carpeta de la caché y, si es la actual, la actualiza en su lugar.
- `refresh_folder()`: vuelve a leer la carpeta actual sin vaciar la tabla; mientras tanto el contador dice
  «Actualizando…». Al llegar, `_on_folder` rehace la tabla, aplica el filtro y restaura selección y
  desplazamiento. Si la fila elegida ya no existe (se borró), se limpia la selección y el detalle.
- Navegar a otra carpeta sigue mostrando «Cargando…».
- Una línea bajo la tabla: «N elementos · actualizado HH:MM:SS».
- Ruta: tramos como hoy; los separadores son botones con menú. El menú lista las carpetas (no los objetos)
  del nivel; la carpeta del tramo siguiente va marcada. Si ese nivel no está en caché, el menú muestra
  «Cargando…» y pide la carpeta; al llegar se llena.
- Las respuestas que llegan para una carpeta que ya no es la actual se guardan en la caché, sin pintarse.

## Pruebas

- Quitar el árbol no rompe crear, editar, borrar, ver ni descargar (las pruebas que usaban el árbol pasan a la
  tabla de la carpeta).
- F5 con una fila elegida y la tabla desplazada: misma fila elegida, mismo desplazamiento, sin «Cargando…».
- Borrar el objeto elegido: desaparece de la tabla y el detalle queda vacío, sin perder la carpeta.
- Desplegable de la ruta: lista los pozos o wellbores hermanos y lleva a ellos; uno no leído se llena al llegar.
