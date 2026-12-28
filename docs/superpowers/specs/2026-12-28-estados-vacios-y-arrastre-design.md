# Estados vacíos y arrastre a la ventana: diseño (lote 4)

**Estado:** Aprobada (2026-12-28). Este documento se reconstruyó después de un cambio de contenedor; recoge las decisiones aprobadas.

## Intención
Cada vista vacía debe decir qué falta y ofrecer el siguiente paso. Y arrastrar un archivo a la ventana debe importarlo donde corresponde, sin buscar el diálogo.

## Estados vacíos
- Un componente común `EmptyState`: icono decorativo, diagnóstico en una frase y, si hay, un botón con el paso siguiente.
- Vistas: Fuentes WITS0 («Nueva fuente»), Auditoría («Ir a Transmisión»), Mapeo («Asistente…»), Servidor WMLS (contenidos y detalle: «Conectar» sin conexión; «Ver carpetas» con conexión), Visor («Ver carpetas», porque vive dentro de la sección del Explorador), Cuarentena de correcciones.
- El botón de detalle cambia según el estado: sin conexión ofrece «Conectar»; conectado ofrece «Ver carpetas».

## Arrastre a la ventana
- Solo importa archivos; no abre nada más.
- Perfiles (`.json`, `.db`) → Mapeo de canales.
- `.csv` → se prueba primero como perfiles; si no lo es, como encuesta.
- Encuestas (`.xlsx`, `.xlsm`, `.txt`, `.xml`, `.csv`) → Servidor WMLS, como trayectoria del wellbore seleccionado.
- Una encuesta sin conexión o sin wellbore seleccionado muestra el motivo en la barra.
- Un archivo no soportado (p. ej. `.xsd`, grabaciones) muestra en la barra qué formatos se aceptan.

## Barra inferior
- Se quita el texto «Sin conexión al servidor» de la izquierda: el semáforo WMLS ya lo muestra.

## Desviaciones aplicadas durante la implementación
- El botón del visor dice «Ver carpetas», no «Conectar».
- Un `.csv` se prueba primero como perfiles.
- La encuesta requiere conexión y wellbore.

## Fuera de alcance
- Importar `.xsd` y grabaciones: no existe importador.
- Arrastre con el ratón en Windows: pendiente de verificación en Windows.
