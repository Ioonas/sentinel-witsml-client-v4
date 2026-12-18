# Visor de objetos WITSML

La pestaña «Vista» del explorador (Servidor WMLS) dibuja el objeto elegido. Es la pestaña que se abre por defecto. Con ella abierta, elegir un log, una trayectoria o un mudLog lo dibuja sin más clics. Al bajar con las flechas por la lista se espera 250 ms antes de leer, para no leer cada objeto que se cruza. Con el Resumen o el XML abiertos no se leen datos; al volver a la Vista se lee lo elegido.

- **Leyendo:** el visor muestra «Leyendo …» con las filas leídas hasta ahora.
- **Error:** si la lectura falla, la Vista dice por qué y ofrece «Reintentar».
- **Ampliar:** el botón de la esquina (o Esc para salir) oculta la carpeta para que la gráfica ocupe el ancho.
- **Objetos borrados:** la Vista nunca muestra un objeto que ya no existe (ver `docs/explorador-servidor.md`).

Diseño: `docs/superpowers/specs/2026-12-16-refinamiento-ui-y-visor-design.md`.

## Log

- **Pistas:** el índice va hacia abajo (profundidad o tiempo) y hay una pista por curva. Cada pista muestra su nombre, unidad y escala (mín. — máx.). Los números se escriben legibles: miles con espacio y sin notación científica (17 500 — 18 500, no 1.75e+04).
- **Huecos:** un valor nulo corta la línea; no se une con el dato siguiente.
- **Curvas:** por defecto se dibujan las 4 primeras. El ícono de columnas abre un menú para elegir otras.
- **Zoom:**
  - la rueda del ratón acerca o aleja alrededor del cursor;
  - arrastrar desplaza la vista;
  - doble clic, o el ícono de ver todo, vuelve al log completo.
- **Cursor:** una línea punteada sigue al ratón. El índice aparece resaltado sobre el eje, y el valor de cada curva en esa fila, en negritas bajo el nombre de su pista.
- **Tramo visible:** la barra muestra qué tramo se ve y de cuánto («2410 – 2910 de 2032 – 3531 m»).
- **Encabezado de pista:** un clic en el nombre de la curva abre un menú para quitarla, reemplazarla por otra o agregar una curva.
- **Teclado** (con la gráfica enfocada): + y − para el zoom, ↑ ↓ RePág AvPág para desplazarse, Inicio para ver todo y Fin para ir al último dato.
- **Límites:**
  - se dibujan como máximo las últimas 20 000 filas, y la barra avisa cuando hay más;
  - con más filas que píxeles, cada franja dibuja su mínimo y su máximo, de modo que ningún pico desaparece.
- **Limitación actual:** el log se lee completo, por partes según GetCap, y luego se recorta. Un log muy grande tarda lo mismo que descargarlo.

## Trayectoria

- **Vistas:** planta (N/S contra E/W) y perfil (TVD contra sección vertical), con rejilla y marcas en los dos ejes.
- **Cabezal y fondo:** el triángulo marca la primera estación y el círculo la última.
- **Cursor:** al pasar sobre una estación, el tooltip da su número, MD, TVD, N/S, E/W y sección vertical (y si tiene dogleg alto). Con más de 80 estaciones se dibuja solo la línea.
- **Dogleg alto:** las estaciones que superan el umbral de Configuración se resaltan.
- **Datos faltantes:** si el servidor no trae TVD, N/S o E/W, se calculan con mínima curvatura.

## MudLog

- **Columna:** muestra los intervalos de geología por profundidad. Cada intervalo se reparte según el porcentaje de cada litología.
- **Leyenda y nombres:** arriba, una leyenda con el color de cada litología presente. Los nombres van en español aunque el servidor los mande en inglés (sandstone → Arenisca).
- **Colores:**

  | Litología | Color |
  |---|---|
  | Arenisca | amarillo |
  | Lutita | verde grisáceo |
  | Arcilla y limolita | marrones |
  | Caliza | azul |
  | Dolomía | lila |
  | Evaporitas | gris claro |
  | Carbón | gris oscuro |
  | Desconocida | gris |

- **Descripción:** va a la derecha; el tooltip trae el intervalo completo.

## Seguir

- **Qué hace:** con «Seguir» marcado, el visor vuelve a leer el objeto cada 10 s, conserva el zoom y, en los logs, muestra el último dato.
- **Cuándo se habilita:** solo en objetos que crecen (`objectGrowing`). Si el objeto se eligió desde el árbol, donde ese dato no se conoce, se permite.
- **Selección cambiada:** si llega una respuesta de un objeto que ya no está elegido, se descarta.

## Pruebas

- `tests/unit/test_view_data.py`: índices, huecos, recorte, reducción de puntos, marcas del eje, survey e intervalos.
- `tests/ui/test_object_viewer.py`: pistas, zoom, menú de curvas, tooltips, mudLog, trayectoria y mensajes.
- `tests/ui/test_server_explorer.py`: abrir la Vista, respuestas tardías y Seguir.
