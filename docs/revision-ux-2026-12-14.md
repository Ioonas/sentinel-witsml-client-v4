# Revisión de interfaz y experiencia (14 de diciembre de 2026)

**Estado:** En revisión · Skills: `ui-review` y `ui-polish`.

Revisé 57 capturas de las 5 secciones, sus estados (sin conexión, error, conectado, vacío, en uso) y los diálogos, a 1280 y 1024 px, en tema oscuro y claro, y con letra del sistema de 14 pt. Las correcciones se comprobaron volviendo a renderizar las mismas pantallas.

## Corregido

| # | Hallazgo | Corrección |
|---|---|---|
| M1 | Mapeo descartaba cambios sin avisar al cambiar de perfil o de sección | Indicador "• Cambios sin guardar" y diálogo Guardar / Descartar / Cancelar, también al navegar y al cerrar |
| M2 | "El servidor no tiene pozos visibles" quedaba visible con pozos cargados | El aviso pasa al estado vacío del árbol y desaparece al haber pozos |
| M3 | Error técnico "WmlsHttpError: HTTP 401…" | Mensajes para personas, con el siguiente paso: credenciales, certificado TLS, servidor no encontrado |
| M4 | Se podía pulsar Conectar otra vez mientras conectaba | Campos y botón bloqueados ("Conectando…"); se desbloquean si falla |
| M5 | Auditoría vacía con el encabezado a media pantalla | El estado vacío ocupa el lugar de la tabla |
| — | Al conectar a un servidor vacío, Actualizar y Nuevo quedaban deshabilitados (error encontrado al corregir M2) | Las acciones se actualizan al conectar |
| S6 | Faltaban estados vacíos con siguiente paso | Árbol y detalle, Fuentes y Mapeo; unidad del índice por omisión `m` (antes `Mm`) |
| S7 | Badges "Detenida" y "Sin conexión" parecían botones | Badge inactivo sin fondo |
| S8 | "Secreto" | "Contraseña" |
| S9 | Acciones de perfiles y de canales mezcladas | Títulos de sección "Perfiles" y "Canales"; los botones de canales van junto a su tabla |
| S10 | Tabla de mapeo cortada a 1024 px | Botones de perfiles en dos filas, columna "Despl." con tooltip; todas las columnas visibles |
| S11 | Sin estado global | Barra inferior con la conexión y las fuentes activas ("1 fuente enviando") |
| S12 | Sin atajos | F5 Actualizar, Ctrl+F Buscar, Ctrl+S Guardar, Ctrl+N Nuevo |
| S13 | Cerrar con fuentes activas las detenía sin preguntar | Confirmación que nombra las fuentes |
| A11y | La letra fija de 10 pt ignoraba "Aumentar el tamaño del texto" de Windows | El tamaño base sale de la fuente del sistema (mínimo 10 pt) y los títulos escalan; a 14 pt ya no se cortan la navegación, las etiquetas ni las tablas |

## Para después

- Recordar el tamaño de la ventana y la posición de los divisores entre sesiones.
- Íconos en la navegación lateral.
- Selector visual de pozo, wellbore y log en el diálogo de fuente, en lugar de escribir los UID.
