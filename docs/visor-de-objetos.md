# Visor de objetos WITSML

La pestaña «Vista» del explorador (Servidor WMLS) dibuja el objeto elegido. Se abre de tres maneras: con doble clic, con el ícono del ojo en la barra o con «Ver» en el menú contextual.

Diseño: `docs/superpowers/specs/2026-12-16-refinamiento-ui-y-visor-design.md`.

## Log

- **Pistas:** el índice va hacia abajo (profundidad o tiempo) y hay una pista por curva. Cada pista muestra su nombre, unidad y escala (mín. — máx.).
- **Huecos:** un valor nulo corta la línea; no se une con el dato siguiente.
- **Curvas:** por defecto se dibujan las 4 primeras. El ícono de columnas abre un menú para elegir otras.
- **Zoom:**
  - la rueda del ratón acerca o aleja alrededor del cursor;
  - arrastrar desplaza la vista;
  - doble clic, o el ícono de ver todo, vuelve al log completo.
- **Valores:** al pasar el cursor se ven el índice y el valor de cada curva en esa fila.
- **Límites:**
  - se dibujan como máximo las últimas 20 000 filas, y la barra avisa cuando hay más;
  - con más filas que píxeles, cada franja dibuja su mínimo y su máximo, de modo que ningún pico desaparece.
- **Limitación actual:** el log se lee completo, por partes según GetCap, y luego se recorta. Un log muy grande tarda lo mismo que descargarlo.

## Trayectoria

- **Vistas:** planta (N/S contra E/W) y perfil (TVD contra sección vertical), con el rango de cada eje debajo.
- **Dogleg alto:** las estaciones que superan el umbral de Configuración se resaltan.
- **Datos faltantes:** si el servidor no trae TVD, N/S o E/W, se calculan con mínima curvatura.

## MudLog

- **Columna:** muestra los intervalos de geología por profundidad. Cada intervalo se reparte según el porcentaje de cada litología.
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
