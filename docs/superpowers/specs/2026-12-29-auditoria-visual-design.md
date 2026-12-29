# Auditoría visual y correcciones de interfaz · diseño

Fecha: 2026-12-29 · Estado: aprobado (“Adelante”, 2026-12-29); recomendaciones de Q1–Q3 aceptadas

## Intención

Corregir fallos visuales que el operador ve a diario: texto cortado, espacios que no separan elementos,
controles que no se leen y ventanas emergentes con etiquetas pegadas. No se rediseña nada; se aplica el
estilo que la app ya usa.

## Alcance

Relevamiento hecho con el cliente real offscreen (QT_QPA_PLATFORM=offscreen), sin conexión a servidores,
en tema claro y oscuro, a 1280×720 y 1920×1080, en las seis secciones y en 9 diálogos y ventanas emergentes
(fuente, destino, unidad, asistente, plantilla, servidor, contraseña, paleta de comandos, guía de inicio y
confirmación). 24 capturas de ventana y 16 de diálogos. No verificado en Windows: DPI 125/150 % y ventana
maximizada siguen pendientes.

## Hallazgos

Severidad: A = el operador no puede leer o actuar; B = se lee pero se ve mal; C = pulido.

| # | Dónde | Hallazgo | Sev. |
|---|---|---|---|
| 1 | Fuentes WITS0 y Transmisión, lista de fuentes | Sin separación entre fuentes; el sub-renglón de la fuente seleccionada se pega a la siguiente. Nombres largos se envuelven sin sangría. | B |
| 2 | Todos los QComboBox | Borde del estilo Fusion (derecha e inferior, oscuro) que no coincide con el borde redondeado del tema. | B |
| 3 | Servidor WMLS, barra superior | URL, Usuario y Contraseña apretados; placeholders truncados («Cuenta de servi…», «Cont…»). | A |
| 4 | Servidor WMLS, estados vacíos | Los dos recuadros quedan desalineados verticalmente. | C |
| 5 | Servidor WMLS y Mapeo | Botones solo de ícono sin texto visible (navegación, duplicar, descargar). | B |
| 6 | Mapeo, columna de botones izquierda | Cuadrícula irregular: dos botones de texto, dos de ícono, y «Importar» con «descargar» en otra fila. | C |
| 7 | Mapeo, tabla de canales | Encabezados «Offset» y «Descripción» no coinciden con la alineación de sus celdas. | B |
| 8 | Configuración, tabla de servidores | Encabezados centrados sobre celdas alineadas a la izquierda; el nombre toca el borde de la celda. | B |
| 9 | Configuración, Trayectorias | El campo «Umbral de dogleg» es más bajo que los demás campos. | B |
| 10 | Diálogo de destino | «Desplazamiento de profundidad» pegado al campo, sin separación. | B |
| 11 | Diálogo de unidad | Placeholder de «Prueba» cortado. | C |
| 12 | Guía de inicio | El último párrafo de la columna izquierda queda pegado al pie; los pasos se envuelven sin sangría. | A |

## Enfoque propuesto

1. **Espacios entre fuentes (1):** separación vertical de los elementos de la lista y sangría del sub-renglón,
   con un solo cambio en el estilo de listas. Se aplica a todas las listas de fuentes y destinos.
2. **Combos (2):** un solo ajuste en la hoja de estilo que elimina el marco residual del estilo Fusion; la
   prueba es un render de cada combo en claro y oscuro.
3. **Alineación de tablas (7, 8):** cada columna toma la alineación de su tipo (texto a la izquierda, cifras a
   la derecha) en encabezado y celda. Regla única en `ui/tables.py`.
4. **Textos cortados (3, 11):** anchos mínimos y placeholders más cortos donde el texto no cabe a 1280×720.
5. **Etiquetas de diálogo (10):** espacio mínimo entre etiqueta y campo en los formularios.
6. **Guía de inicio (12):** la columna se desplaza sin cortar el último párrafo; sangría de pasos.
7. **Botones de ícono (5, 6):** se mantiene el ícono y se agrega texto corto o ayuda visible; la cuadrícula
   de Mapeo se reordena en filas de igual ancho.

## Verificación

- Prueba de render por hallazgo: captura antes y después, comparada en tema claro y oscuro, a 1280×720.
- Matriz de diseño existente (`tests/ui/test_design_matrix.py`) ampliada a Mapeo, Servidor y Configuración.
- Suite completa en verde.

## Decisiones que requieren tu aprobación

- **Q1 (aprobada):** ¿Se cambian los botones solo de ícono por botones con texto (más claro, ocupa más espacio), o se
  mantienen los íconos con una ayuda al pasar el cursor? Recomendación: texto corto en los de acción
  (Duplicar, Descargar); ícono con ayuda en navegación (atrás, adelante, subir).
- **Q2:** ¿La guía de inicio se muestra en una ventana más alta, o sigue en el tamaño actual con
  desplazamiento? Recomendación: desplazamiento, sin cambiar el tamaño.
- **Q3:** ¿La verificación final la hace el responsable en Windows con DPI 125/150 %? Recomendación: sí.
