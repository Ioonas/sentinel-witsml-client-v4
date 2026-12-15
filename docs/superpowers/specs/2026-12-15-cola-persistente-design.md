# Proyecto 1 · Cola persistente con gzip y compresión de Auditoría — diseño

**Estado:** En revisión

## Intención

Que ningún dato de una fuente WITS0 se pierda cuando la transmisión se interrumpe: por red caída, servidor ocupado, contraseña vencida, rechazo de datos o cierre de la app. Las filas esperan en disco, comprimidas, y salen en orden cuando el destino vuelve. El operador ve cuánto disco usa la cola frente al espacio libre y recibe alertas antes de que sea un problema.

Es la base de los proyectos siguientes: el módulo Transmisión (2) muestra esta cola por destino y el módulo de corrección (3) trabaja sobre su cuarentena.

## Decisiones del usuario

- **Orden de los proyectos** (15-dic-2026): 1 cola persistente → 2 Transmisión → 3 corrección de errores (punto B) → 4 explorador del servidor → SLA.
- **Almacenamiento dinámico:** la cola no tiene un tamaño fijo y crece lo que haga falta.
- **Alertas por volumen**, midiendo el espacio que usa la cola contra el espacio disponible en el disco.
- **El ID de correlación queda solo en Auditoría.**

## Hechos del servidor y de Docs que fijan el diseño

- **El DataStore no acepta peticiones comprimidas.** La spec D-01 solo exige gzip en las respuestas; un `GetVersion` enviado con gzip responde HTTP 400 (prueba del 15-dic). gzip se usa solo en disco; al enviar, el lote viaja como XML normal.
- **Límites por envío (GetCap actual):** un log admite hasta 10 000 filas y 920 000 puntos (filas × curvas); trayectoria y mudLog, 10 000 nodos. Rige el valor actual del servidor.
- **Orden estricto:** filas fuera de orden → −1056. La cola es FIFO por destino.
- **Meta de autonomía:** 14–15 días sin conexión (modo de gracia, propuesta del ecosistema).

## Objetivos

1. Toda fila mapeada para un destino pasa por la cola en disco, haya red o no. Con red sale de inmediato.
2. La cola sobrevive al cierre de la app y retoma sola al abrirla.
3. Sin duplicados al reconectar: se descarta lo que el servidor ya tiene (`endIndex`).
4. Un lote rechazado por sus datos no bloquea para siempre: pasa a cuarentena por decisión del operador.
5. Alertas de volumen y un tope de seguridad que protege el disco del sistema.
6. La Auditoría se comprime con gzip a partir de una antigüedad configurable.

## No objetivos

- Enviar comprimido al servidor; no lo soporta.
- Corregir los datos en cuarentena (es el proyecto 3). Aquí solo se aparta, se reintenta o se descarta.
- Cola para el panel Servidor WMLS; las altas y ediciones manuales siguen siendo directas.
- Cifrar la cola: son datos de perforación en el equipo del operador, igual que hoy en memoria.

## Anti-objetivos (sería un fracaso aunque funcione)

- Perder o reordenar filas en silencio.
- Llenar el disco del sistema hasta impedir que Windows o la app funcionen.
- Que el envío en vivo se vuelva más lento que hoy porque cada fila espera una escritura en disco.

## Enfoques considerados

| Enfoque | Ventaja | Costo | Elegido |
|---|---|---|---|
| **SQLite en WAL con segmentos gzip** | Transacciones atómicas: un segmento se borra solo cuando el servidor confirmó. Resiste cierres bruscos. Viene en la biblioteca estándar. Permite consultar cuánto hay por destino. | Un archivo de base que hay que compactar de vez en cuando | **Sí** |
| Archivos `.gz` por segmento en carpetas por destino | Simple de inspeccionar | Borrar y confirmar no es atómico; muchos archivos pequeños; el orden depende de los nombres | No |
| Un `.jsonl.gz` de solo agregar por destino | Escritura muy barata | No se puede borrar lo confirmado sin reescribir el archivo; un corte deja el gzip truncado | No |

## Diseño

### Almacenamiento

- **Archivo:** `cola.db` en la carpeta de datos (junto a `config.json` por defecto). En Configuración › Cola se puede elegir otra carpeta, por ejemplo otro disco.
- **Modo:** SQLite con `journal_mode=WAL` y `synchronous=NORMAL`.
- **Tabla `segments`:**
  - `id`: entero autoincremental; define el orden.
  - `dest_key`: fuente + destino + servidor + log.
  - `well`, `wellbore`, `log`.
  - `mnemonics` y `units`: las de esas filas.
  - `first_index`, `last_index`, `rows`.
  - `payload`: BLOB con gzip de las filas como texto CSV, una por línea, la primera columna es el índice.
  - `created`, `attempts`, `state` (`pending` o `quarantine`) y `last_error`.
- **Dinámico:** no hay tamaño fijo; la base crece lo necesario. Al vaciarse se compacta con `VACUUM`, solo con la cola vacía y en segundo plano, para devolver el espacio.

### Escritura (por fuente, en el hilo que hoy hace `pump`)

- Las filas mapeadas se juntan en memoria y se guardan como un segmento en cada turno del temporizador, que es de 1 s. Así, un cierre brusco pierde como máximo un segundo, y nunca algo ya confirmado.
- Un segmento lleva las filas de un solo destino con las mismas curvas. Si el perfil cambia, se abre un segmento nuevo.

### Envío

- Se leen los segmentos `pending` más viejos del destino, en orden de `id`, y se juntan hasta los límites de GetCap.
- Se envían con `UpdateInStore`. Si el servidor responde con éxito, esos segmentos se borran en la misma transacción.
- **Red, saturación o credenciales:** los segmentos quedan como están y suben `attempts`. Se sigue la `SendPolicy` actual: backoff, Retry-After o pausa por credenciales.
- **Rechazo de datos (código WMLS < 0):** el destino se detiene igual que hoy, en «Error de datos». El operador elige:
  - **«Reintentar»:** reenvía el mismo lote.
  - **«Apartar y continuar»:** el lote pasa a cuarentena y sigue lo demás. El orden se respeta porque las filas siguientes son posteriores.
  - **«Descartar lote»:** con confirmación, y queda registrado en Auditoría.
- **Al preparar o reconectar:** se lee el `endIndex` del log y se borran de la cola las filas con índice menor o igual. Esto reemplaza al `resume_after` en memoria.

### Volumen y alertas

- **Medida:** uso de la cola = tamaño de `cola.db` + `-wal` + `-shm`, comparado con el espacio total que le queda disponible (uso + libre en esa unidad, con `shutil.disk_usage`). La interfaz lo muestra así: «Cola: 120 MB · 2 % del espacio disponible (5.8 GB libres)».
- **Frecuencia:** el espacio se mide cada 10 s y después de cada segmento grande.
- **Niveles configurables en Configuración › Cola:**
  - Aviso: 50 %.
  - Alto: 75 %.
  - Crítico: 90 %.
  - Reserva mínima del disco: 2 GB libres.
- **Alertas:**
  - Cada cambio de nivel queda en Auditoría («Cola en aviso», «Cola alta», «Cola crítica», «Cola normal»), igual que «Fuente callada».
  - Hay un indicador de color en la barra de estado.
  - En Fuentes WITS0 cada destino muestra lo pendiente: filas, MB y antigüedad del dato más viejo.
- **Tope de seguridad:** al llegar a la reserva mínima, la cola deja de aceptar filas nuevas y conserva las más viejas. Las filas rechazadas se cuentan («N filas no guardadas por falta de disco»), y se registra en Auditoría una alerta crítica. En cuanto hay espacio, vuelve a guardar sola.

  Es mi propuesta, porque el usuario no eligió entre conservar lo viejo o lo nuevo: protege el sistema y evita huecos al inicio del tramo.

### Cambios de destino con datos en cola

- Cada segmento guarda su pozo, wellbore, log y curvas. Si el operador cambia el log de un destino, lo ya encolado se envía a donde iba y lo nuevo, al log nuevo.
- Al borrar un destino o una fuente con datos en cola, la app pregunta si se descartan (y lo registra en Auditoría) o si se cancela el borrado para enviarlos primero.

### Arranque y cierre

- **Al abrir la app:** cada fuente con destinos ve lo pendiente en su cola y lo envía cuando la fuente inicia o cuando el destino se reintenta. Si hay datos pendientes de una fuente detenida, Fuentes WITS0 lo indica con «Datos en cola».
- **Al cerrar:** se guarda el segmento abierto. Si quedan datos pendientes, el diálogo de cierre dice cuántos y que se enviarán al volver a abrir.

### Compresión de Auditoría

- En Configuración › Auditoría: «Comprimir operaciones con más de N días», con 7 por defecto y un rango de 1 a 365.
- Al abrir la app y una vez al día:
  - las entradas de `audit.jsonl` y de sus rotados más viejas que N días pasan a `audit-AAAA-MM.jsonl.gz`, un archivo por mes, y se agregan si el archivo ya existe;
  - lo mismo hace `audit-xml.jsonl` con `audit-xml-AAAA-MM.jsonl.gz`.
- Los comprimidos no se borran solos.
- El panel Auditoría sigue mostrando lo reciente y tiene «Incluir historial comprimido» para buscar en los `.gz`. El detalle de un error encuentra su XML también en los `.gz`.

## Restricciones

- Python estándar (`sqlite3`, `gzip`, `shutil`), sin dependencias nuevas.
- Una sola conexión SQLite por hilo; la escritura y el envío de un destino ocurren en el mismo hilo.
- Seguir la arquitectura hexagonal: dominio puro (segmentos, niveles de alerta), un puerto de cola y un adaptador SQLite.
- Las fuentes solo en monitoreo no usan cola.
- Textos en español.
- Pruebas: unitarias para el dominio y el adaptador (con archivo temporal), de interfaz para indicadores y alertas, y en vivo:
  - con la red cortada simulada, encolar y luego vaciar contra el DataStore sin duplicados ni huecos, comprobado con GetFromStore;
  - un rechazo −1056 que pasa a cuarentena.

## Decisiones tomadas por el diseñador (revisables)

- Segmento por turno de 1 s.
- Reserva mínima de 2 GB y niveles 50/75/90 %.
- `VACUUM` solo con la cola vacía.
- Compresión de Auditoría a 7 días, con archivos mensuales.
- «Apartar y continuar» como salida de un rechazo, antes de que exista el módulo de corrección.
- Al borrar un destino con datos en cola, la app pregunta antes de descartarlos.
- El espacio se mide cada 10 s.

## Queda a criterio del constructor

Nombres internos, cómo se reparte el temporizador entre guardar y enviar, el formato exacto del CSV dentro del gzip (siempre que conserve el texto del índice tal cual) y la migración de lo que haya en memoria al arrancar la nueva versión (no hay nada que migrar, porque hoy la cola no se guarda).
