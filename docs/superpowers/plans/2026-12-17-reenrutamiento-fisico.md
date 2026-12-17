# Re-enrutamiento físico — plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** cada fuente puede leer canales del perfil desde otro código físico de la trama, sin tocar el perfil.

**Architecture:**
- Dominio puro: `features/channel_mapping/domain/routing.py`. Contiene `ChannelRoute`, `routed()`, `route_problems()` y `live_candidates()`.
- La fuente guarda las rutas (`SourceConfig.routes`).
- El controlador aplica `routed()` al construir cada alimentador.
- Transmisión → Canales muestra la columna «Llega en» y abre `RouteDialog`.

**Tech Stack:** Python 3.14, PySide6, pytest.

**Spec:** `docs/superpowers/specs/2026-12-17-reenrutamiento-fisico-design.md`

## Global Constraints
- Códigos de 4 dígitos.
- Módulo de licencia `advanced_routing` para crear o cambiar rutas; las existentes se conservan y se pueden quitar.
- La unidad de origen debe ser compatible con la unidad del canal y no aplica al índice.

## Review Focus
1. Perfil cambiado después de crear rutas (el canal ya no existe): la ruta se ignora al transmitir y se informa como error al editar. Prueba en Task 1.
2. Ruta al propio código: se descarta. Prueba en Task 1.
3. Configuración vieja sin `routes`: se carga con lista vacía. Prueba en Task 2.
4. Re-enrutar el índice de profundidad: la fila toma el índice del código físico. Prueba en Task 1.
5. Licencia retirada con rutas existentes: transmitir sigue funcionando y quitarlas está permitido. Prueba en Task 1.

---

### Task 1: Dominio de rutas
**Files:** Create `features/channel_mapping/domain/routing.py`; Test `tests/unit/test_routing.py`

**Interfaces — Produces:**
- `ChannelRoute(code: str, physical: str, from_unit: str = "")`
- `clean_routes(routes) -> List[ChannelRoute]`: quita las rutas hacia el propio código y los duplicados por código; gana la última.
- `routed(profile, routes) -> MappingProfile`: ignora las rutas a códigos que el perfil no tiene.
- `route_problems(profile, routes, previous=(), gate=AllowAllGate(), frame=None) -> Tuple[List[str], List[str]]`: devuelve (errores, avisos).
- `live_candidates(profile, routes, frame) -> List[Tuple[str, str]]`: (código, valor) de la trama que el perfil no lee, ordenados por código.

- [ ] Pruebas:
  - `routed` cambia el código de un canal y el del índice;
  - con unidad de origen min/m → m/h, el factor sale de la conversión;
  - una ruta a un código ausente se ignora;
  - errores: código de 3 dígitos, unidad incompatible, unidad en el índice, licencia (nueva ruta sin módulo; una ruta igual a la anterior sí se acepta);
  - avisos: físico compartido, físico igual al código nativo de otro canal, físico ausente en la trama;
  - `clean_routes` descarta la ruta al propio código;
  - `live_candidates` excluye los códigos ya leídos;
  - `build_row` con el perfil re-enrutado lee el código físico.
- [ ] Implementar y hacer el commit.

### Task 2: Persistencia y controlador
**Files:** Modify `features/wits0_ingestion/domain/sources.py`, `shared/config_store.py`, `features/wits0_ingestion/presentation/controller.py`; Test `tests/unit/test_routing.py` y `tests/ui/test_route_controller.py`

**Interfaces — Produces:**
- `SourceConfig.routes: List[ChannelRoute]`
- `SourceConfig.physical(code) -> str`
- `Wits0Controller.set_routes(source, routes) -> str`: mensaje para el usuario; lanza `ValueError` si hay errores.

- [ ] Pruebas:
  - ida y vuelta por JSON;
  - una configuración sin `routes` se carga;
  - `set_routes` guarda, rechaza errores y devuelve un mensaje con los avisos;
  - el alimentador de un destino usa el código físico.
- [ ] Implementar y hacer el commit.

### Task 3: Interfaz en Transmisión → Canales
**Files:** Create `features/transmission/presentation/route_dialog.py`; Modify `transmission_panel.py`; Test `tests/ui/test_route_dialog.py`

- [ ] Pruebas:
  - la columna «Llega en» muestra ⇄ 0141 y su tooltip;
  - el último valor sale del código físico;
  - con selección múltiple, «Re-enrutar…» abre el diálogo con esas filas;
  - el diálogo deshabilita «Aplicar» con errores y muestra avisos;
  - aplicar guarda; «Quitar re-enrutamiento» deja la lista sin esas rutas;
  - el menú contextual ofrece las dos acciones.
- [ ] Implementar, revisar capturas y hacer el commit.

### Task 4: Documentación, Notion y push
- [ ] `docs/transmision.md` (sección Re-enrutamiento), página de Notion, push e informe.
