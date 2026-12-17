# Re-enrutamiento físico con perfiles reutilizables — diseño

Fecha: 2026-12-17 · Estado: aprobado (enfoque 1).

## Intención

Los perfiles de mapeo son reutilizables. Un mismo perfil (por ejemplo Depth_RN) sirve a varios equipos, y aporta el código WITS estándar, el mnemónico, la unidad y la descripción, con el autocompletado del catálogo WITS. Pero cada equipo cablea a su manera, y a veces manda un dato por otro código: ROPA (0113) llega por 0141.

El re-enrutamiento físico, que ya tenía el cliente viejo, dice de qué código de la trama se lee cada canal, sin tocar el perfil. El usuario elige qué canales re-enrutar.

## Decisiones tomadas por el usuario

- Navegación con barra lateral.
- Perfiles reutilizables.
- Destinos ilimitados como en el v4.
- **Enfoque 1:** el re-enrutamiento vive en la fuente, no en el perfil.

## Enfoques considerados

1. **En la fuente** (elegido). El perfil queda como estándar del servicio y cada fuente guarda solo sus excepciones («0113 → llega en 0141»).
2. **En el perfil**, como el cliente viejo. Rompe la reutilización: haría falta una copia del perfil por equipo.
3. **Variantes de perfil** que heredan del base. Es más maquinaria (herencia y propagación de cambios) para el mismo resultado que el enfoque 1.

## Comportamiento

- **Qué guarda la fuente:** `SourceConfig.routes: List[ChannelRoute]`, con `ChannelRoute(code, physical, from_unit="")`.
  - `code`: código del perfil. Puede ser el de un canal o el del índice.
  - `physical`: código de 4 dígitos de la trama de donde se lee.
  - `from_unit`: opcional; la unidad en la que llega el dato re-enrutado. Si se indica, el factor y el desplazamiento se calculan con la conversión `from_unit → unidad del canal` en lugar de los del perfil. No aplica al índice.
- **Aplicación:** `routed(profile, routes)` devuelve una copia del perfil con los códigos (y, si aplica, factor y desplazamiento) sustituidos. El alimentador de cada destino usa esa copia, así que `build_row` no cambia. Una ruta hacia el propio código no hace nada y se descarta al guardar.
- **Errores, que impiden guardar:**
  - el código físico no tiene 4 dígitos;
  - la ruta apunta a un código que no está en el perfil;
  - la unidad de origen no es compatible con la del canal;
  - la ruta tiene unidad de origen y es la del índice;
  - se crea o cambia una ruta sin el módulo de licencia `advanced_routing`. Las rutas que ya existían se conservan y se pueden quitar aunque la licencia ya no lo permita, como en el cliente viejo.
- **Avisos, que permiten guardar:**
  - dos canales leen el mismo código físico;
  - el código físico es el código nativo de otro canal del perfil que no está re-enrutado (los dos leerán el mismo dato);
  - el código físico no llegó en la última trama recibida.
- **Interfaz, en Transmisión → Canales:**
  - **columna «Llega en»:** el código físico; un re-enrutado se marca con ⇄ y su tooltip explica la ruta;
  - **valores:** «Último valor» y «Tendencia» salen del código físico;
  - **selección:** se pueden elegir varios canales; «Re-enrutar…» (botón y clic derecho) abre el diálogo para los seleccionados, y «Quitar re-enrutamiento» los devuelve a su código del perfil;
  - **diálogo:** una fila por canal elegido, con Código, Mnemónico, «Llega en» y «Unidad de origen».
    - «Llega en» es un campo editable que propone los códigos que llegan en vivo y el perfil no usa, con su valor («0141 · 21.3»). El autocompletado del catálogo WITS dice qué es cada código.
    - «Unidad de origen» es opcional y solo ofrece unidades compatibles.
    - Los errores y avisos se muestran en el diálogo; «Aplicar» se deshabilita si hay errores.
- **Al guardar:** el cambio se guarda en la configuración y la transmisión en marcha lo aplica al reiniciarla. Un mensaje lo indica, igual que con los canales.

## No metas

- Re-enrutar dentro del perfil.
- Re-enrutar los códigos de fecha y hora de un índice de tiempo con dos códigos.
- Cambiar la pantalla Fuentes WITS0, que muestra la trama cruda tal como llega.

## Pruebas

- **Dominio:** `routed`, errores y avisos, licencia, conversión con unidad de origen y persistencia.
- **Interfaz:** la columna «Llega en», el valor en vivo leído del código físico, el diálogo con sus validaciones, quitar el re-enrutamiento y la selección múltiple.
- **Alimentador:** una fila se construye leyendo el código físico.
