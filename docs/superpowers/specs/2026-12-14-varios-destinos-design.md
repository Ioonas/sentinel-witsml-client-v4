# Fase 1: varias salidas por fuente WITS0

**Estado:** Aprobada (Jhon, 14-dic-2026, «Comienza con la fase 1»). Origen: tarjetas de servidor del cliente anterior (`witsml_server_card.py`, `witsml_servers_container_widget.py`).

## Intención

Una fuente WITS0 envía sus datos a varios servidores a la vez (por ejemplo: primario, respaldo e interno), cada uno con su propio log destino. Un servidor caído no debe frenar a los demás ni perder datos. Así v4 sustituye al cliente anterior en campo.

## Objetivos

- Cada fuente tiene una lista de **destinos**. Cada destino lleva:
  - **Servidor:** la conexión del panel Servidor WMLS u otro servidor con su propia URL y cuenta.
  - **Log destino:** pozo, wellbore y log (UID y nombre).
  - **Canales:** todos los del perfil o solo algunos.
  - **Desplazamiento de profundidad** (solo logs de profundidad; se suma al índice).
  - **Activo** o pausado.
- Cada destino envía por su cuenta: tiene su cola, su hilo de envío y su estado.
- Estado y contadores por destino: estado, filas enviadas, en cola, lotes, errores, latencia del último envío, último índice y último error.
- Contraseñas de otros servidores guardadas cifradas con Windows DPAPI (propuesta técnica del ecosistema: «Almacén local (DPAPI)»), nunca en `config.json`.
- El segundo destino en adelante requiere el módulo `multi_server`; el primero siempre está permitido.

## No objetivos

- Servidores WITSML 1.3.1.1: v4 solo admite 1.4.1.1.
- Destinos de trayectoria o mudLog: la fase 1 es solo para logs.
- Replicar datos históricos entre servidores.

## Antiobjetivos

- **Bloquear la cuenta de servicio.** La especificación del DataStore, §8.1, bloquea 15 minutos tras 5 fallos consecutivos, y más de 20 intentos por minuto y por IP devuelven 429. Un destino con credencial rechazada **no reintenta solo**.
- Que un destino lento retrase a los demás.
- Perder filas en silencio. Si se descarta algo, se cuenta y se muestra.
- Guardar secretos en texto plano.

## Enfoques considerados

1. **Un emisor por destino, con cola propia y envíos en paralelo (elegido).** Las tramas se reparten a todos los destinos; cada uno tiene su `LogFeeder` (cola ordenada) y solo un envío en curso a la vez. Aísla las fallas y conserva el orden por log.
2. **Una sola cola y envíos en serie a cada servidor.** Es más simple, pero un timeout de 60 s en un servidor retrasa a todos.
3. **Enviar solo al primario y dejar que el servidor replique.** El DataStore no replica, así que no aplica.

## Diseño

### Dominio

- `features/wits0_ingestion/domain/destinations.py`:
  - `Destination`: `name`, `use_panel_connection: bool`, `url`, `user`, `well`, `wellbore`, `log`, `log_name`, `channels: List[str]` (vacía = todos), `depth_offset: float = 0`, `enabled = True`. Tiene `errors(profile)`.
  - `SendPolicy`: clasifica cada fallo y decide qué hacer:
    - **Credencial rechazada** (HTTP 401/403): el destino se detiene hasta que el usuario actúe.
    - **Saturación** (HTTP 429/503): espera el `Retry-After`; si no viene, usa la espera exponencial.
    - **Red o timeout:** espera exponencial de 2 s a 60 s.
    - **Error WMLS de datos** (código negativo): el destino se detiene con el mensaje y el lote queda en cola; el botón «Reintentar» lo reanuda.
- `SourceConfig.destinations: List[Destination]`. Migración: si la configuración guardada tiene `target_*` y no tiene destinos, se crea el destino «Principal» con la conexión del panel.
- `MappingProfile.subset(channels)`: perfil con solo esos canales, usado por el emisor de cada destino.
- `LogFeeder(index_offset=...)`: suma el desplazamiento al índice de profundidad.

### Secretos

`shared/secret_store.py`:

- `SecretStore` (protocolo): `get(key)`, `put(key, value)` y `delete(key)`.
- `DpapiSecretStore`: `CryptProtectData`/`CryptUnprotectData` vía `ctypes`, con alcance del usuario de Windows y el archivo `secrets.json` junto a la configuración. La clave es `url|usuario`.
- `MemorySecretStore`: para otros sistemas y para pruebas; no persiste.

### Aplicación

`features/wits0_ingestion/application/fanout.py`:

- `DestinationSender` (un destino): `LogFeeder`, estado, contadores y política. Expone `on_frame`, `due(now)`, `send_once(now)` y `retry()`.
- Cola máxima de 500,000 filas por destino. Si se rebasa, se descartan las más antiguas, se cuentan en `dropped` y se avisa en el estado.
- `Pipeline` reparte cada trama a todos los destinos.
- El controlador programa un trabajo por destino que esté listo (`due`) y que no esté ya enviando. El pool tiene un hilo por destino activo, hasta 8.

### Presentación

- En el diálogo de fuente, la sección **Destinos** tiene una lista con Agregar, Editar y Quitar.
- `DestinationDialog` contiene:
  - Servidor: la conexión del panel u otro servidor, con URL, usuario, contraseña y la casilla «Guardar contraseña cifrada en este equipo».
  - Log destino.
  - Canales, como lista de casillas con los mnemónicos del perfil.
  - Desplazamiento de profundidad.
  - Botón «Probar»: hace GetCap y comprueba que el log exista o se pueda crear.
- En el panel de Fuentes, una tabla de destinos con estado (insignia), enviadas, en cola, errores, latencia y último índice. Acciones: «Reintentar» e «Introducir contraseña…».
- Cada escritura pasa por la auditoría con el servidor del destino.

## Lo que queda al constructor

Textos finales, tamaños, el orden de columnas y los nombres internos de métodos auxiliares, dentro del estilo Industrial Slate.
