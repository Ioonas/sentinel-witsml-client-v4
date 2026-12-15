# Cola de transmisión en disco

Las filas que una fuente WITS0 manda a cada destino esperan en disco hasta que el servidor confirma que las recibió. Si la red se cae, el servidor se satura, la contraseña vence o se cierra la app, no se pierde nada: los datos salen en orden cuando el destino vuelve.

Diseño: `docs/superpowers/specs/2026-12-15-cola-persistente-design.md`.

## Dónde y cómo se guarda

- **Archivo:** `cola.db` (SQLite en modo WAL), junto a `config.json`. En Configuración › Cola de transmisión se puede elegir otra carpeta, por ejemplo otro disco; el cambio aplica al volver a abrir la app.
- **Segmentos:** cada turno (1 s) guarda las filas nuevas de cada destino como un segmento. El segmento lleva su pozo, wellbore, log y curvas, y las filas comprimidas con gzip, en CSV con el texto del índice tal cual.
- **gzip solo en disco:** el DataStore no acepta peticiones comprimidas. La spec D-01 solo exige gzip en las respuestas, y un `GetVersion` enviado con gzip responde HTTP 400 (prueba del 15-dic-2026). Al enviar, cada lote viaja como XML normal.
- **Tamaño dinámico:** la cola no tiene tope fijo; crece según haga falta. Cuando se vacía por completo, se compacta (`VACUUM`) para devolver el espacio al disco.

## Envío

- **Todo pasa por la cola, haya red o no.** Con red, el segmento sale en el mismo turno.
- **Orden estricto por destino:** primero sale lo más viejo y los datos en vivo van detrás, porque el servidor rechaza filas fuera de orden (−1056).
- **Lotes según el GetCap del destino:** hasta `maxDataNodes` filas, y menos si filas × curvas supera `maxDataPoints`. Hoy el log admite 10 000 filas y 920 000 puntos.
- **Se borra solo lo confirmado:** un segmento sale de la cola únicamente cuando el servidor respondió con éxito.
- **Sin duplicados al reconectar:** al preparar el log se lee su `endIndex` y se descarta de la cola lo que el servidor ya tiene. Cubre la respuesta perdida por timeout.
- **Al cambiar el perfil o el log del destino:** lo ya encolado sale con las curvas y al log con que se guardó; lo nuevo sale con lo nuevo.

## Rechazos de datos

Si el servidor rechaza un lote por sus datos (−1056, −452, −443…), el destino se detiene en «Rechazado por el servidor», igual que antes. En Fuentes WITS0 aparece una barra roja con el motivo y tres salidas:

| Acción | Qué hace |
|---|---|
| **Reintentar** | Reenvía el mismo lote (después de corregir el perfil o el servidor). |
| **Apartar y continuar** | Pasa el lote a cuarentena y sigue con lo demás. Queda en Auditoría («Lote a cuarentena»). El módulo de corrección de errores (proyecto 3) trabajará sobre la cuarentena. |
| **Descartar lote…** | Borra el lote de la cola, con confirmación. Queda en Auditoría («Filas descartadas»). |

## Volumen y alertas

- **Medida:** cada 10 s se compara lo que ocupa la cola (`cola.db` + `-wal` + `-shm`) con el espacio que le queda disponible en su disco: `cola ÷ (cola + libre)`. Por ejemplo: «Cola: 120 MB · 2 % del espacio disponible (5.8 GB libres)».
- **Niveles configurables:** aviso 50 %, alto 75 % y crítico 90 %. Cada cambio de nivel queda en Auditoría («Cola en aviso», «Cola alta», «Cola crítica», «Cola normal») y se ve en la barra de estado con el color del nivel. Al abrir la app, una cola normal no genera entrada.
- **Reserva del disco:** 2 GB por defecto, configurable. Al alcanzarla, la cola deja de guardar filas nuevas para no dejar sin espacio a Windows ni a la app. Conserva las más viejas y cuenta las no guardadas (tooltip de «En cola»). En cuanto vuelve a haber espacio, sigue guardando sola.

## Dónde se ve

- **Fuentes WITS0 › Destinos › En cola:** «1 200 filas · 3 KB · desde 10:41», también con la fuente detenida. El tooltip suma las filas en cuarentena y las no guardadas por falta de espacio.
- **Lista de fuentes:** una fuente detenida con datos pendientes dice «Datos en cola: N filas». Se envían al iniciarla.
- **Barra de estado:** el uso de la cola, cuando hay algo en ella o un nivel distinto de normal.
- **Al cerrar la app:** si quedan filas pendientes, el aviso dice cuántas y que se enviarán al volver a abrir.
- **Al eliminar una fuente o quitar un destino con datos en cola:** se pide confirmación; si se acepta, las filas se descartan y queda en Auditoría.

## Verificado en vivo

`tests/integration/test_live_queue.py`, contra el DataStore (15-dic-2026):

1. Con la red caída simulada se encolan 60 filas en 3 turnos y la app «se cierra».
2. Mientras tanto el servidor recibe las filas 1–20 por otro camino (respuesta perdida).
3. Al reabrir, la cola vacía exactamente lo que falta: el log queda con las filas 1–60, sin duplicados ni huecos.
4. Un segmento fuera de orden recibe −1056, se aparta a cuarentena y la fila siguiente llega.
