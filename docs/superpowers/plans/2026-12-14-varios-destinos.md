# Varias salidas por fuente: plan de implementación

> **Para agentes:** usar superpowers:executing-plans. Los pasos usan casillas (`- [ ]`).

**Objetivo:** que una fuente WITS0 envíe a varios logs y servidores a la vez, con un emisor por destino independiente.

**Arquitectura:** dominio puro (`destinations.py`, `SendPolicy`), secretos con DPAPI, un emisor por destino (`fanout.py`) que el controlador programa en paralelo, y la interfaz en el diálogo y el panel de Fuentes.

**Tecnología:** Python 3.14, PySide6, httpx, ctypes (DPAPI), pytest.

**Diseño:** `docs/superpowers/specs/2026-12-14-varios-destinos-design.md`

## Restricciones globales

- 401/403: el destino se detiene sin reintentar (la §8.1 de la especificación del DataStore bloquea con 5 fallos).
- 429/503: se respeta `Retry-After`; si no viene, espera exponencial.
- Red o timeout: espera exponencial de 2 s a 60 s.
- Error WMLS con código negativo: el destino se detiene y el lote queda en cola.
- Cola máxima por destino: 500,000 filas; se descartan las más antiguas, contadas en `dropped`.
- Las contraseñas nunca se guardan en `config.json` ni en los registros. Claves del almacén: `url|usuario`.
- Los destinos a partir del segundo requieren el módulo `multi_server`.

## Foco de revisión

1. Configuración antigua con `target_*`: al cargarla se crea el destino «Principal» con la conexión del panel. La prueba está en la tarea 1.
2. Un destino con canales que ya no existen en el perfil: error claro antes de arrancar. La prueba está en la tarea 1.
3. Un destino caído mientras otro funciona: el que funciona sigue enviando. La prueba está en la tarea 3.
4. Contraseña rechazada: un solo intento, y no reintenta hasta que el usuario actúe. La prueba está en la tarea 3.
5. La conexión del panel se desconecta mientras un destino la usa: el destino pasa a «Sin conexión» y reintenta sin perder la cola. La prueba está en la tarea 4.

---

### Tarea 1: Destinos en el dominio y la migración

**Archivos:**
- Crear: `features/wits0_ingestion/domain/destinations.py`.
- Modificar: `sources.py`, `shared/config_store.py`, `features/channel_mapping/domain/mapping.py` (`subset`).
- Pruebas: `tests/unit/test_destinations.py`.

**Produce:**
- `Destination` (dataclass, campos del diseño) con `server_label() -> str` y `errors(profile: Optional[MappingProfile]) -> List[str]`.
- `SourceConfig.destinations: List[Destination]`.
- `MappingProfile.subset(mnemonics: Sequence[str]) -> MappingProfile`.
- `SendPolicy` y `Outcome`: `classify(exc) -> Outcome(kind, wait_s, message)`, con `kind` en `"auth"`, `"busy"`, `"network"` y `"data"`.

**Pruebas:**
- Un destino sin log da un error.
- Un canal que el perfil no tiene da un error que nombra el mnemónico.
- `subset(["ROPA"])` deja un solo canal.
- La configuración antigua migra a un destino «Principal» con `use_panel_connection=True`.
- `classify(WmlsHttpError(401))` da `auth`.
- 429 con `Retry-After=7` da `busy` con 7 s.
- `ConnectError` da `network` con 2 s, luego 4 s, y no pasa de 60 s.
- Un `WmlsError` con código negativo da `data`.

### Tarea 2: Almacén de secretos

**Archivos:**
- Crear: `shared/secret_store.py`.
- Pruebas: `tests/unit/test_secret_store.py`.

**Produce:**
- `SecretStore` (protocolo) con `get(key) -> Optional[str]`, `put(key, value)` y `delete(key)`.
- `MemorySecretStore`.
- `DpapiSecretStore(path)`.
- `default_secret_store(dir) -> SecretStore`: devuelve DPAPI en Windows y memoria en otros sistemas.

**Pruebas:**
- La memoria hace ida y vuelta.
- El cifrado de DPAPI se inyecta, así que la prueba corre en Linux: el archivo no contiene la contraseña en claro.
- `delete` borra la entrada.

### Tarea 3: Emisor por destino y reparto de tramas

**Archivos:**
- Crear: `features/wits0_ingestion/application/fanout.py`.
- Modificar: `pipeline.py` (lista de emisores) y `feeder.py` (`index_offset`, tope de cola y `dropped`).
- Pruebas: `tests/unit/test_fanout.py`.

**Produce:**
- `DestinationSender(destination, feeder, clock)` con `state`, `stats`, `on_frame(frame, t)`, `due(now) -> bool`, `send_once(now) -> int`, `retry()` y `snapshot() -> dict`.
- Estados: `ready`, `sending`, `waiting`, `auth`, `data_error`, `paused`.
- `Pipeline(transport, senders: List[DestinationSender], ...)`.

**Pruebas:**
- Con dos destinos, si uno lanza `ConnectError` el otro sigue enviando.
- 401: un solo intento; `due` queda falso hasta `retry()`.
- La espera exponencial se respeta con un reloj falso.
- El desplazamiento de profundidad 10 hace que la fila 100 salga como 110.
- Con el tope de cola, se descartan las filas más antiguas y se cuentan.

### Tarea 4: Controlador con emisores en paralelo

**Archivos:**
- Modificar: `features/wits0_ingestion/presentation/controller.py` y `main.py` (`port_factory` y `secrets`).
- Pruebas: `tests/ui/test_destinations_ui.py`, la parte del controlador.

**Produce:**
- `Wits0Controller(store, wmls, *, transport_factory=None, port_factory=None, secrets=None)`.
- `destination_state` (señal: fuente, destino, dict).
- `retry_destination(source, dest)`.
- `set_password(url, user, pwd, remember)`.
- Un trabajo por destino listo; el pool tiene hasta 8 hilos.

**Pruebas:**
- Dos destinos FakeWmls reciben filas.
- Una fuente con un destino de otro servidor sin contraseña da el error «Falta la contraseña de …».
- Sin `multi_server`, la fuente con dos destinos no arranca.

### Tarea 5: Interfaz de destinos

**Archivos:**
- Crear: `features/wits0_ingestion/presentation/destination_dialog.py`.
- Modificar: `sources_panel.py` (sección de destinos en el diálogo y tabla de estado en el panel).
- Pruebas: `tests/ui/test_destinations_ui.py`.

**Pruebas:**
- El diálogo valida y carga los canales del perfil.
- «Guardar contraseña cifrada» llama a `secrets.put`.
- La tabla del panel muestra un destino por fila con su estado.
- «Reintentar» llama a `retry_destination`.
- Hacer capturas con 2 destinos, uno caído.

### Tarea 6: Verificación

- [ ] Suite completa en vivo, con dos destinos contra el DataStore de prueba (dos logs SWC-TEST) y limpieza.
- [ ] Actualizar la documentación (`docs/wits0-y-mapeo.md`, `docs/licencias.md`) y Notion.
- [ ] Push.
