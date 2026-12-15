# Módulo Transmisión — plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** sección «Transmisión» con los pasos fuente → mapeo → canales → destinos, catálogo de servidores y selector de pozo, wellbore y log desde el servidor.

**Architecture:**
- El modelo crece con `ServerConfig`, `Destination.server` y `SourceConfig.channels`, con migración al cargar.
- `Wits0Controller` gana el catálogo, los canales efectivos y la exploración remota asíncrona.
- La presentación suma:
  - `features/transmission/presentation/` (panel, selector remoto, editor de destino);
  - `features/settings/presentation/servers_group.py`.

**Tech Stack:** Python 3.14, PySide6, pytest.

**Spec:** `docs/superpowers/specs/2026-12-15-modulo-transmision-design.md`

## Global Constraints

- El formato de `config.json` solo agrega campos; lo viejo se sigue leyendo.
- Las contraseñas solo van al SecretStore (clave `url|user`).
- Toda llamada al servidor va en el QThreadPool del controlador, con callback al hilo de la interfaz.
- La curva índice siempre se transmite. Textos en español.

## Review Focus

- Un config sin `servers` con destinos de otra URL migra a una entrada del catálogo por URL y usuario, sin duplicar si dos destinos comparten servidor (Tarea 1).
- Al borrar un servidor en uso se informa qué destinos lo usan (Tarea 3).
- Si el servidor no responde en el selector, se ve el error sin bloquear el diálogo (Tarea 4).
- Al desmarcar un canal que un destino tiene en «Solo estos», se avisa del conflicto (Tarea 6).
- Si el perfil cambia de curvas, la selección de canales descarta las que ya no existen (Tarea 1).

---

### Tarea 1: Modelo y migración

**Files:** `shared/config_store.py`, `features/wits0_ingestion/domain/destinations.py` y `sources.py`; tests en `tests/unit/test_server_catalog.py`.

**Interfaces:**
- `ServerConfig(name, url, user)` con `errors()` y `secret_key`.
- `AppConfig.servers: List[ServerConfig]`.
- `Destination.server: str = ""`.
- `SourceConfig.channels: List[str]`.
- `effective_channels(source, dest, profile) -> List[str]`, que devuelve los mnemónicos sin el índice.
- `link_servers(config) -> int`: migra y devuelve cuántos destinos enlazó.

- [ ] **Tests:**
  - Migración: dos destinos con la misma URL y usuario dan 1 entrada, con nombre = host.
  - Nombres repetidos dan «host (2)».
  - Canales efectivos: propios > fuente > todos; se descartan los que no existen en el perfil.
  - Ida y vuelta por `ConfigStore`.
- [ ] Fallar, implementar, pasar y hacer commit.

### Tarea 2: Controlador

**Interfaces:**
- `servers`, `put_server(server, previous_name="")` (propaga `url`/`user` a los destinos) y `delete_server(name)`, que lanza `ValueError` con los destinos que lo usan.
- `server_port(name)`.
- `browse(server: str, kind: str, parents: tuple, done)`: lista `(uid, nombre)` de wells, wellbores o logs. `server=""` usa la conexión del panel.
- `create_well(server, uid, name, done)` y `create_wellbore(server, well, uid, name, name_well, done)`.
- `set_channels(source, channels)` y `set_profile(source, profile)`.
- `_sender` usa los canales efectivos.

- [ ] **Tests:**
  - `browse` contra `FakeWmls` lista pozos y wellbores.
  - `put_server` con otra URL actualiza los destinos.
  - `delete_server` en uso lanza el error.
  - Con canales de la fuente, el emisor envía solo esos.
- [ ] Fallar, implementar, pasar y hacer commit.

### Tarea 3: Configuración › Servidores

**Interfaces:** `ServersGroup(controller)` con `table`, `add/edit/remove/password/test`, y `ServerDialog`.

- [ ] **Tests:**
  - Agregar un servidor lo guarda.
  - Quitar uno en uso muestra los destinos y no borra.
  - Editarlo propaga a los destinos.
  - Una URL http da error.
- [ ] Fallar, implementar, pasar y hacer commit.

### Tarea 4: Selector remoto

**Interfaces:** `TargetPicker(parent, controller, server)` con `wells`, `wellbores`, `logs` (QListWidget), `new_log_name`, `selection() -> (well, wellbore, log_uid, log_name, name_well, name_wellbore)` y `error_label`.

- [ ] **Tests:**
  - Carga pozos, elegir uno carga sus wellbores y luego sus logs.
  - «Nuevo pozo…» crea y selecciona.
  - Un log nuevo genera un UID desde el nombre, sin espacios.
  - Un error del servidor se muestra.
- [ ] Fallar, implementar, pasar y hacer commit.

### Tarea 5: Editor de destino v2

**Interfaces:** `DestinationEditor(parent, controller, source, dest=None)` con `server_combo`, `pick_btn`, `inherit_channels` y `destination()`.

- [ ] **Tests:**
  - Elegir un servidor del catálogo llena `url`/`user`.
  - El selector llena los UID.
  - «Los de la transmisión» deja `channels=[]`.
  - Los errores bloquean Guardar.
- [ ] Fallar, implementar, pasar y hacer commit.

### Tarea 6: Panel Transmisión y conexión con la app

**Interfaces:** `TransmissionPanel(controller)` con `sources`, `cards`, `channel_table`, `dest_table`, `rejection_bar` y la señal `open_profile(str)`. `SourceDialog(..., connection_only=True)`.

- [ ] **Tests:**
  - La lista muestra las fuentes.
  - Cambiar de perfil lo guarda.
  - Desmarcar canales guarda `SourceConfig.channels` y el índice no se desmarca.
  - «Solo con datos» usa la última trama.
  - La tabla de destinos muestra los estados en vivo.
  - Agregar un destino con el editor lo guarda.
  - `open_profile` lleva a Mapeo.
- [ ] Fallar e implementar. Hacer capturas en oscuro, claro y letra grande, revisarlas y corregir. Commit.

### Tarea 7: Verificación en vivo, documentación, Notion y push

- [ ] Prueba en vivo: `browse` contra el DataStore lista pozos; crear un pozo y un wellbore SWC-TEST desde el controlador y limpiar.
- [ ] Ejecutar la suite completa y comprobar que no quedan restos.
- [ ] Documentación, página de Notion, push y reporte.
