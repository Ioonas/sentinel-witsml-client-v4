# Transmisión

La sección «Transmisión» reúne en una página el recorrido de los datos de una fuente: **fuente WITS0 → perfil de mapeo → canales → servidores de destino**, con el estado en vivo de cada destino y su cola en disco.

Diseño: `docs/superpowers/specs/2026-12-15-modulo-transmision-design.md`.

## La página

- **Lista de fuentes** a la izquierda: «● Equipo 12 · Depth_RN → 2 destinos», o «Sin transmisión (solo monitoreo)» si la fuente no tiene perfil. Debajo, «Nueva fuente…».
- **Cuatro tarjetas:**
  1. **Fuente:** tipo y dirección de la conexión, con «Editar conexión…». El diálogo muestra solo la conexión y conserva el perfil, los canales y los destinos. Arriba están Iniciar y Detener, y el estado de recepción.
  2. **Mapeo:** el perfil (combo), su índice y cuántas curvas tiene. «Editar en Mapeo» abre ese perfil en la sección Mapeo de canales. Cambiar de perfil vuelve la selección de canales a «todos», porque otro perfil tiene otras curvas. Mientras la fuente recibe, el selector está deshabilitado: detén la transmisión para cambiar el perfil.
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


## Re-enrutamiento físico

Los perfiles de mapeo son reutilizables: un mismo perfil (Depth_RN, por ejemplo) sirve a varios equipos con el código WITS estándar, el mnemónico y la unidad de cada canal. Cuando un equipo manda un dato por otro código (ROPA, que en el perfil es 0113, llega por 0150), se re-enruta en la transmisión de ese equipo, sin tocar el perfil.

- **Columna «Llega en»** (Canales): el código de la trama del que se lee cada canal. Los re-enrutados llevan ⇄, y el tooltip explica la ruta y qué es ese código según WITS. «Último valor» y «Tendencia» salen del código físico.
- **Re-enrutar:** se seleccionan uno o varios canales (Ctrl o Mayús) y se usa «Re-enrutar…» o el clic derecho. Para cada canal, el diálogo pide:
  - **Llega en:** propone los códigos que están llegando y el perfil no lee, con su valor; con el autocompletado del catálogo WITS se puede escribir cualquier código.
  - **Valor ahora:** lo último que llegó por ese código y qué es.
  - **Unidad de origen**, opcional: si el equipo manda el dato en otra unidad, la transmisión la convierte. No aplica al índice.
- **Quitar re-enrutamiento:** los canales seleccionados vuelven a su código del perfil.
- **Validación:**
  - **Errores, que impiden aplicar:** código físico que no tiene 4 dígitos, unidad incompatible, unidad de origen en el índice, código que no está en el perfil, o licencia sin el módulo «Re-enrutamiento físico» para crear o cambiar rutas. Las rutas que ya existían se conservan y se pueden quitar.
  - **Avisos, que permiten aplicar:** un código físico que alimenta varias curvas, o que no llegó en la última trama.
- **Cuándo aplica:** con la fuente recibiendo, el cambio aplica al detenerla y volver a iniciarla.
- **Dónde se guarda:** en la fuente (`routes` en la configuración), con el código del perfil, el código físico y la unidad de origen.

## Unidades propias de un destino

Un destino puede registrar algunas curvas en otra unidad de la misma magnitud que la del perfil. Sirve, por ejemplo, para el log de un cliente que tiene SPPA en psi mientras el principal la tiene en Pa. Se convierten solo para ese destino, después de la regla del perfil.

- Antes de enviar a un log que ya existe, se comparan sus unidades con las que se envían. Una diferencia se reporta sin esperar al -452 (otro servidor podría guardar el dato con la unidad equivocada).
- «Cómo corregirlo», para esa revisión y para el -452 del DataStore:
  - nombra la curva y las dos unidades;
  - si son de la misma magnitud, ofrece «Enviar SPPA en psi a este destino». Esto guarda la unidad propia, convierte lo que espera en la cola (filas y encabezado) y reintenta; no se descarta nada.
  - si no son de la misma magnitud, lo explica y no ofrece corrección.
- El editor del destino muestra sus unidades propias y permite quitarlas.

## Una conexión por equipo

Varias transmisiones del mismo equipo (misma IP y puerto TCP, mismo puerto UDP o serie), por ejemplo una duplicada con otro perfil, comparten una sola conexión. Muchos equipos aceptan un solo cliente, y un puerto UDP o serie no se abre dos veces. Cada transmisión recibe los mismos datos. La conexión se cierra al detener la última, y la tarjeta Fuente dice con cuál se comparte.

## Lo que no se envía

En Destinos, «Enviadas» muestra «N · M sin enviar». El tooltip separa:
- las filas de repaso (índice menor o igual al ya enviado: un log de profundidad no acepta datos más arriba);
- las tramas sin índice;
- los valores fuera del rango válido, que se enviaron como nulo.

Al detener la transmisión, Auditoría registra «Filas no enviadas» por destino.

## Contraseña rechazada en Auditoría

Un destino con la contraseña rechazada (401/403) deja una entrada «Contraseña rechazada», una sola vez y no una por reintento. Al volver a enviar deja «Contraseña aceptada».

## Recibir primero y transmitir lo grabado (18-dic-2026)

- **Iniciar** recibe y graba; si la fuente ya tiene perfil y destino, también transmite.
- **Transmitir…** aparece cuando la fuente recibe sin transmitir o tiene algo grabado: empieza a enviar sin cortar la recepción, desde ahora o desde lo grabado. **Dejar de transmitir** sigue grabando.
- Estado: Transmitiendo, Recibiendo y grabando, Recibiendo o Detenida. Debajo del nombre, «Para transmitir falta: …» hasta que se pueda.
- El perfil se elige mientras la fuente solo recibe; se bloquea al transmitir.
- **Opciones** en la tarjeta Fuente: Reanudar al abrir, Exportar y Borrar lo grabado.
- **Repaso:** lo que el log de profundidad no acepta va a `<log>-repaso` (por tiempo). «Enviadas» muestra «N · M al repaso»; «sin enviar» queda para lo que ni el repaso aceptó.
- Filas no enviadas: además de al detener, un resumen cada hora mientras transmite, solo si cambió.
- **Primer arranque:** el diálogo del servidor pide la contraseña; un destino nuevo propone «Principal» o «Respaldo» y el último servidor usado (o el único del catálogo); una fuente nueva toma el único perfil; «Crear perfil…» vuelve a Transmisión y asigna el perfil a la fuente elegida; con transmisiones configuradas la app abre en Transmisión.
- **1280×720 con letra grande:** tarjetas, barra de rechazo y pestañas se desplazan juntas; Editar destino y los diálogos de objetos desplazan su contenido y dejan errores y botones abajo.

Ver `docs/grabacion-wits0.md`.

## Reanudar al abrir

Una transmisión en marcha al cerrar la app (o al cortarse la luz) arranca sola al volver a abrirla, si tiene «Reanudar al abrir» (activado por omisión). Detenerla a mano evita que se reanude. Queda «Reanudada al abrir» o, con el motivo, «No se pudo reanudar» en Auditoría. Junto con «Abrir la aplicación al iniciar sesión en Windows» (Configuración › Inicio), el equipo vuelve a transmitir tras un reinicio sin que nadie la abra. Un destino que usa la conexión del panel no envía hasta conectar el panel; mientras tanto la fuente graba.
