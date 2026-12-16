# Transmisión

La sección «Transmisión» reúne en una página el recorrido de los datos de una fuente: **fuente WITS0 → perfil de mapeo → canales → servidores de destino**, con el estado en vivo de cada destino y su cola en disco.

Diseño: `docs/superpowers/specs/2026-12-15-modulo-transmision-design.md`.

## La página

- **Lista de fuentes** a la izquierda: «● Equipo 12 · Depth_RN → 2 destinos», o «Sin transmisión (solo monitoreo)» si la fuente no tiene perfil. Debajo, «Nueva fuente…».
- **Cuatro tarjetas:**
  1. **Fuente:** tipo y dirección de la conexión, con «Editar conexión…». El diálogo muestra solo la conexión y conserva el perfil, los canales y los destinos. Arriba están Iniciar y Detener, y el estado de recepción.
  2. **Mapeo:** el perfil (combo), su índice y cuántas curvas tiene. «Editar en Mapeo» abre ese perfil en la sección Mapeo de canales. Cambiar de perfil vuelve la selección de canales a «todos», porque otro perfil tiene otras curvas.
  3. **Canales:** cuántos se transmiten («10 de 30 canales»), más la curva índice.
  4. **Destinos:** cuántos hay y si alguno tiene problemas, con «Agregar destino…».
- **Pestaña Canales:**
  - una casilla por canal del perfil, con código, mnemónico, unidad, último valor recibido y tendencia;
  - «Todos», «Ninguno» y «Solo con datos», que marca lo que llegó en la última trama;
  - la curva índice siempre se transmite;
  - sin ningún canal marcado no se guarda: se avisa;
  - si un destino tiene canales propios que la transmisión ya no envía, se avisa cuáles.
- **Pestaña Destinos:**
  - columnas en este orden: destino, estado, enviadas (el último índice va en el tooltip), en cola, canales («10/30», o «4/30 · propios»), servidor y ubicación (el detalle con UID va en el tooltip);
  - botones Agregar, Editar, Quitar y Reintentar, y la barra de rechazo de la cola (Apartar y continuar, Descartar lote);
  - quitar un destino con datos en cola pide confirmación.
- **Guardado:** los cambios se guardan al momento. Con la fuente recibiendo, se avisa que aplican al detenerla y volver a iniciarla.

## Canales de cada destino

Un destino recibe sus propios canales si los tiene («Solo estos para este destino»). Si no, recibe los de la transmisión; si la transmisión no eligió, todos los del perfil. Los canales que el perfil ya no tiene se descartan solos.

## Editor de destino

- **Servidor:** «Conexión del panel Servidor WMLS», un servidor del catálogo o «Nuevo servidor…». Indica si la cuenta tiene contraseña guardada y permite escribirla.
- **Pozo, wellbore y log:** «Elegir en el servidor…» abre un selector en tres columnas (pozos, wellbores, logs), ordenado por nombre, consultado al servidor del destino. Desde ahí se puede:
  - crear un pozo o un wellbore («Nuevo pozo…», «Nuevo wellbore…»);
  - elegir «＋ Log nuevo…» con su nombre: el UID se genera sin espacios ni acentos y el log se crea al primer envío.

  Los UID quedan visibles con «Ver y editar los UID».
- **Desplazamiento de profundidad** (solo logs de profundidad) y **canales**: los de la transmisión o solo algunos.

## Catálogo de servidores (Configuración › Servidores de destino)

- Cada entrada tiene nombre, URL https y usuario. La contraseña va cifrada con DPAPI y se comparte con los destinos que usan ese servidor.
- La tabla muestra qué destinos lo usan. Editar un servidor actualiza todos esos destinos, y uno en uso no se puede quitar: se dice dónde se usa.
- «Probar conexión» consulta los pozos visibles para la cuenta.
- **Migración automática:** al abrir la app, los destinos que ya tenían URL y usuario propios se enlazan a una entrada del catálogo (una por URL y usuario, con el nombre del host).

## Verificado en vivo

`tests/integration/test_live_transmission.py` (15-dic-2026): desde un servidor del catálogo con la contraseña de la sesión, se crearon un pozo y un wellbore SWC-TEST y se listaron pozos, wellbores y logs contra el DataStore; al terminar se borraron.

## Novedades del 16-dic-2026

- **Primeros pasos.** Sin fuentes, la página muestra los cuatro pasos (servidor de destino, perfil, fuente y destinos), con lo hecho marcado y el siguiente botón resaltado. «Crear perfil…» abre el asistente en Mapeo.
- **Servidores en línea.**
  - Cada 30 s, al abrir la app, al cambiar una contraseña o con «Comprobar servidores», se hace `GetVersion` a cada servidor que usa algún destino. El resultado puede ser: En línea (con latencia), Sin conexión, Servidor ocupado, Falta la contraseña o Contraseña rechazada.
  - La columna Servidor lo muestra con un punto de color, con el detalle en el tooltip, y la tarjeta Destinos cuenta cuántos servidores están en línea y cuántos sin conexión, aunque la fuente esté detenida.
  - Tras un 401/403 no se vuelve a probar con la misma contraseña, para no bloquear la cuenta.
- **Log al momento.** En el selector, «＋ Log nuevo…» con nombre crea el log en el servidor al pulsar «Crear log y usarlo», con la curva índice y todas las curvas del perfil.
- **Duplicar transmisión.** «Duplicar…» copia conexión, perfil, canales y destinos con un nombre libre («(copia)»). Los destinos de la copia quedan sin log, para que dos fuentes no escriban en el mismo, y la página dice el siguiente paso. Un destino incompleto aparece como «Incompleto: …».
- **Rechazos y corrección.**
  - La barra de rechazo aparece sobre las pestañas, con el primer destino rechazado aunque no haya fila elegida, y trae «Cómo corregirlo…».
  - «Cuarentena (N)» abre los lotes apartados y «Contraseña…» queda en la barra de Destinos.
  - Ver `docs/correccion-de-errores.md`.
- **Fuentes WITS0.** Quedó para la conexión, la consola y las tramas, con «Abrir en Transmisión». La tabla de destinos ya no está ahí.
- **Selectores al día.** Perfiles, fuentes, servidores y objetos nuevos aparecen sin reabrir la sección:
  - Transmisión escucha perfiles, servidores y la conexión del panel;
  - Mapeo actualiza su lista sin perder la edición en curso;
  - el asistente agrega las fuentes que empiezan a recibir;
  - lo que Transmisión crea en un servidor aparece en el árbol del panel Servidor WMLS si es el mismo servidor.

