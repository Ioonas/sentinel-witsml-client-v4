# Refinamiento de la interfaz y visor de objetos WITSML — diseño

Fecha: 2026-12-16 · Estado: aprobado («Adelante») · Va antes de la integración SLA.

## Intención

Antes de SLA, la app debe leerse con menos texto. Los íconos con tooltips explican las acciones, los flujos son más directos y el explorador del Servidor WMLS tiene menos carga visual. Además, los objetos WITSML del servidor se pueden **ver** gráficamente, igual que hoy la vista previa de la trayectoria al crearla.

## Metas

1. **Visor de objetos** dentro del explorador, como pestaña «Vista» junto a Resumen y XML:
   - **Log:** pistas verticales al estilo de registro de pozo. El índice (profundidad o tiempo) va hacia abajo y hay una pista por curva elegida, con su nombre, unidad y escala (mín.–máx.). Los huecos (valores nulos) se ven como cortes de la línea. Zoom vertical con la rueda y arrastre para desplazar.
   - **Trayectoria:** planta y perfil, reutilizando el dibujo de `SurveyPreview`; las estaciones con dogleg alto van resaltadas.
   - **MudLog:** una columna de intervalos (tope y base) coloreada por litología. Al pasar el cursor se ven el tipo, el porcentaje y la descripción.
   - **«Seguir»:** si el objeto crece (`objectGrowing`), el visor vuelve a leer cada 10 s mientras la casilla esté marcada.
   - Se abre con «Ver» (ícono) en la barra, con doble clic sobre un objeto o desde el menú contextual.
2. **Iconografía:** un juego SVG propio (Lucide, licencia ISC) en `assets/icons/`, teñido según la paleta del tema. Las acciones frecuentes pasan a botón de solo ícono con tooltip; las destructivas (Borrar, Borrar datos, Descartar lote) conservan el texto.
3. **Tooltips informativos**, con una regla común: cada botón de solo ícono dice «Acción · qué pasa después»; cada encabezado de columna explica qué mide; los tooltips de estado dicen qué hacer.
4. **Explorador con menos carga visual:**
   - **Conexión:** una vez conectado, la fila de conexión se pliega a una línea («● wcat @ witsml.sentinel.com.mx · Cambiar»).
   - **Barra única de íconos:** acciones y navegación quedan en una sola barra, en este orden: Atrás, Adelante, Arriba, ruta, (espacio), Nuevo, Actualizar, Ver, Agregar datos, Editar, Descargar, Detalle, filtro y Borrar.
   - **Árbol:** oculto por defecto y con un botón para mostrarlo, porque la ruta ya da la ubicación.
   - **Tabla:** las columnas son Nombre (con ícono por tipo), Tipo y Rango. UID y Último cambio van en el tooltip de la fila.
5. **Flujos:** recorrer las secciones con la revisión de UX (`ui-review`) y corregir lo que bloquee o confunda.

## No metas

- Edición de datos dentro del visor; el visor es de lectura.
- Vista 3D de la trayectoria.
- Exportar la gráfica como imagen (posible mejora futura).
- Cambiar la lógica de transmisión, cola o corrección.

## Antimetas

- Una app de íconos sin palabras que nadie entiende: todo ícono lleva tooltip y nombre accesible, y las acciones peligrosas conservan el texto.
- Un visor que congele la interfaz con logs grandes: la lectura va en segundo plano y el dibujo reduce los puntos al ancho en píxeles.

## Restricciones

- Sin dependencias nuevas: el visor se dibuja con `QPainter`, como `SurveyPreview`. Los SVG se pintan con `QtSvg`, que ya viene en PySide6.
- La lectura del log respeta los límites de GetCap (10 000 filas / 920 000 puntos por solicitud): se usa `read_log`, que ya pagina. El visor pide como máximo 20 000 filas; si el log tiene más, lo avisa y muestra el tramo final.
- Temas claro y oscuro, y letra grande (BIGFONT).
- Las pruebas existentes siguen pasando. Los nombres de los widgets que usan las pruebas (`append_btn`, `delete_btn`, etc.) se conservan.

## Enfoques considerados

1. **QPainter propio (elegido):** como `SurveyPreview`. Sin dependencias, control total del estilo y del tema, y la reducción de puntos queda a nuestro cargo.
2. **QtCharts:** ya viene en PySide6 Addons, pero no tiene pistas verticales de registro de pozo y su estilo choca con el tema propio.
3. **matplotlib embebido:** gráficas ricas, pero es una dependencia pesada, lenta al redibujar en vivo y no forma parte de los requisitos.

## Decisiones (mías, corregibles)

- **«Seguir» cada 10 s:** coincide con el ritmo típico de transmisión y no satura el servidor.
- **Curvas visibles por defecto:** las primeras 4 curvas no índice, porque más pistas no caben a 1280 px. Un menú «Curvas…» permite elegirlas.
- **Colores de litología:** una paleta fija por los tipos más comunes (arenisca, lutita, caliza, dolomía, sal y otros) y gris para los desconocidos.
- **Árbol oculto:** el estado (visible u oculto) se recuerda en la configuración local.

## Lo que queda al implementador

- La forma exacta de reducir puntos (mín./máx. por columna de píxel).
- La escala de cada pista; es lineal y se puede elegir.
- Qué íconos concretos de Lucide se usan para cada acción.
