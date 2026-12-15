# Proyecto 2 · Módulo Transmisión — diseño

**Estado:** Aprobado (15-dic-2026)

## Intención

Armar y vigilar en un solo lugar el recorrido completo de los datos: fuente WITS0 → perfil de mapeo → canales que se transmiten → uno o varios servidores de destino. Hoy ese recorrido está repartido entre el diálogo de la fuente, el diálogo de cada destino y la sección Mapeo. Además, los UID de pozo, wellbore y log se escriben a mano.

## Decisiones del usuario

- Sección nueva «Transmisión» (enfoque A), con los cuatro pasos a la vista y el estado en vivo debajo.
- Incluye un catálogo de servidores en Configuración.
- Lleva el punto B del módulo de corrección al proyecto 3; aquí solo se reutiliza la barra de rechazo del proyecto 1.

## Enfoques considerados

| Enfoque | Ventaja | Costo | Elegido |
|---|---|---|---|
| A. Sección «Transmisión» con los 4 pasos y el estado en vivo | Recorrido visible de un vistazo, editable en su lugar | Una sección más | **Sí** |
| B. Asistente paso a paso desde Fuentes | Guía al crear | Editar y vigilar sigue repartido | No |
| C. Pestañas dentro de Fuentes | Menos código | Sección sobrecargada; el recorrido no se ve | No |

## Modelo (sin cambiar el formato de lo guardado, solo agrega campos)

- **`ServerConfig(name, url, user)`** en `AppConfig.servers`. La contraseña sigue en el SecretStore (DPAPI) con la clave `url|user`, la misma que usan los destinos, así que se comparte sola.
- **`Destination.server`:** nombre del servidor del catálogo; vacío con `use_panel_connection=True` es la conexión del panel. `url` y `user` se conservan como copia resuelta.
- **Migración al cargar:** un destino con `url`/`user` sin `server` se enlaza a la entrada del catálogo con esa URL y usuario, y si no existe se crea con el nombre del host (único).
- **Editar un servidor del catálogo** actualiza `url`/`user` de todos los destinos que lo usan. Un servidor en uso no se puede borrar; se avisa qué destinos lo usan.
- **`SourceConfig.channels`:** canales que transmite la fuente; vacío significa todos los del perfil.
- **Canales efectivos de un destino:** sus propios canales, si tiene; si no, los de la fuente; si no, todos. La curva índice siempre va.

## Pantalla «Transmisión»

- **A la izquierda,** la lista de fuentes: «● Equipo 12 · Depth_RN → 2 destinos», o «Sin transmisión (solo monitoreo)» si no tiene perfil. Debajo, «Nueva fuente…».
- **A la derecha,** cuatro tarjetas en una fila (se apilan si no caben):
  1. **Fuente:** tipo y dirección, estado de recepción, botones Iniciar/Detener y «Editar conexión…», que abre el diálogo de la fuente solo con la conexión.
  2. **Mapeo:** combo de perfiles, resumen («índice DMEA (m) · 18 curvas») y «Editar en Mapeo», que lleva a la sección Mapeo con ese perfil abierto.
  3. **Canales:** «14 de 18 canales», con la tabla debajo de las tarjetas.
  4. **Destinos:** cuántos hay y su estado agregado.
- **Debajo, en pestañas:**
  - **Canales:** casilla, código, mnemónico, unidad, último valor y tendencia. Botones «Todos», «Ninguno» y «Solo con datos» (los que llegaron en la última trama). La curva índice aparece marcada y no se puede desmarcar.
  - **Destinos:** tabla en vivo con destino, servidor, pozo / wellbore / log, canales, estado, enviadas, en cola y último índice; botones Agregar, Editar, Quitar y Reintentar; y la barra de rechazo del proyecto 1 (Apartar y continuar, Descartar lote).
- Los cambios se guardan al momento, salvo con la fuente recibiendo: ahí se avisa que aplican al reiniciarla, igual que hoy.

## Editor de destino

- **Datos:** nombre y activo.
- **Servidor:** combo con «Conexión del panel Servidor WMLS», el catálogo y «Nuevo servidor…».
- **Ubicación:** «Elegir en el servidor…» abre un selector conectado al servidor elegido, con la lista de pozos → wellbores → logs (GetFromStore). Ahí también se puede:
  - crear un pozo o un wellbore («Nuevo pozo…», «Nuevo wellbore…»);
  - indicar un log nuevo con su nombre; el UID se genera y el log se crea al primer envío, como hoy.

  Los UID quedan visibles y editables para casos avanzados.
- **Canales:** «Los de la transmisión» o «Solo estos», con casillas.
- **Desplazamiento de profundidad**, como hoy.

## Configuración › Servidores

Lista del catálogo con Agregar, Editar, Quitar, «Contraseña…» y «Probar conexión» (GetVersion y GetCap). El servidor del panel no es parte del catálogo.

## Lo que no cambia

- Fuentes WITS0 sigue con la conexión, la prueba de enlace, la consola, las tramas y su tabla de destinos en vivo.
- Mapeo de canales sigue como editor de perfiles.
- La cola en disco, el envío y la auditoría no cambian.

## Fuera de alcance

Corregir datos en cuarentena (proyecto 3), el explorador completo del servidor (proyecto 4) y el SLA.

## Decisiones del diseñador (revisables)

- El catálogo vive en `config.json`.
- Al migrar, el nombre del servidor es el host.
- Un servidor en uso no se borra.
- Los cambios de la transmisión se guardan al instante.
- «Solo con datos» usa la última trama recibida.
