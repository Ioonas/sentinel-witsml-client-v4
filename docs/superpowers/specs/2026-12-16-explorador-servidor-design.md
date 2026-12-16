# Proyecto 4 · Explorador del servidor — diseño

**Estado:** Aprobado (descripción del 15-dic-2026, orden confirmado; «Continúa» del 16-dic-2026)

## Intención

Que el panel Servidor WMLS se use como un explorador de archivos: ver de un vistazo qué hay en cada pozo y wellbore, con su rango y su último cambio; moverse con atrás, adelante y la ruta; actuar con clic derecho y descargar los datos.

## Diseño

- **Barra de navegación** sobre el contenido:
  - botones Atrás, Adelante y Arriba (Alt+←, Alt+→, Retroceso);
  - ruta clicable, por ejemplo: Servidor › Pozo Tamaulipas 12 › Agujero principal › Logs;
  - un filtro que filtra la carpeta actual por nombre o UID.
- **Tres paneles:**
  - el árbol a la izquierda (como hoy, para saltar a cualquier carpeta);
  - el contenido de la carpeta al centro;
  - el detalle (Resumen y XML) a la derecha.
- **Contenido de la carpeta,** en columnas Nombre, Tipo, UID, Rango y Último cambio. Se consulta con `returnElements=requested`, una sola consulta por carpeta:
  - servidor: pozos (zona horaria, último cambio);
  - pozo: wellbores;
  - wellbore: las carpetas Logs, Trayectorias y MudLogs;
  - carpeta: sus objetos, con el rango (índice inicial y final, md mínima y máxima, o tope y base) y si crecen (●).
  - Si el servidor no acepta la consulta detallada, se lista solo nombre y UID (`id-only`).
- **Doble clic** en una carpeta entra en ella; en un objeto, muestra su detalle.
- **Menú con clic derecho**, en la tabla y en el árbol: Abrir, Nuevo (lo que corresponda), Agregar datos, Editar, Descargar datos…, Guardar XML…, Copiar UID, Copiar ruta, Borrar datos…, Borrar. Cada opción aparece habilitada según el tipo de objeto.
- **Descargar datos:** a CSV con encabezado de mnemónicos y unidades, leído por tramos con los límites del servidor:
  - log: todas sus filas;
  - trayectoria: sus estaciones;
  - mudLog: sus intervalos.
- **Estados:** «Cargando…», carpeta vacía con el botón Nuevo que corresponda, y error con «Reintentar».
- Al crear, editar o borrar, la carpeta actual se vuelve a cargar.

## Enfoques considerados

| Enfoque | Costo | Elegido |
|---|---|---|
| Tres paneles (árbol, contenido, detalle) con barra de navegación | Más ancho de pantalla; el detalle se puede ocultar | **Sí** |
| Solo árbol, con columnas en el árbol | Sin navegación ni contenido de carpeta; mezcla carga perezosa con columnas | No |
| Explorador en una ventana aparte | Duplica conexión y acciones | No |

## Decisiones del diseñador (revisables)

- Una consulta `requested` por carpeta: el rango y el último cambio no salen de leer datos.
- El detalle se puede ocultar con «Detalle» para dejar más espacio al contenido.
- Descargar va a CSV (y XML con «Guardar XML…»); Excel queda para después.
