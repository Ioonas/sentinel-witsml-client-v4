# Selección de canales a enviar en Transmisión (por fuente)

Fecha: 2026-12-29 · Estado: aprobado por el responsable para probarlo («Probemos ese diseño, adelante»).

## Intención

Hoy hay tres niveles de selección que se contradicen: la casilla «Activo» del perfil, la lista de canales de la
fuente y la lista de canales del destino. El operador necesita un solo punto donde decide qué se envía.

## Objetivos

- El perfil define las curvas, unidades, offsets y descripciones. No decide qué se envía.
- Transmisión, por fuente, decide qué canales se envían. Es el único lugar de selección operativa.
- Un destino solo puede **restringir** la selección de su fuente, nunca ampliarla.
- El log se crea con todas las curvas del perfil, así cambiar la selección después no exige curvas nuevas.
- Un mnemónico obsoleto en la fuente no puede enviar todos los canales por accidente.

## No objetivos

- No se cambian las unidades, los offsets ni el re-enrutamiento.
- No se migran los perfiles guardados: el campo `enabled` se conserva y se lee tal cual.

## Enfoques considerados

1. **Activo en el perfil (actual).** Descartado: triplica la fuente de verdad y bloquea el perfil mientras transmite.
2. **Solo en Transmisión, por fuente (elegido).** Un punto de decisión, guardado inmediato, sin bloquear el perfil.
3. **Por destino.** Descartado como selección principal: añade complejidad de UI. Se conserva como restricción.
4. **Solo en el asistente.** Descartado como único lugar: no sirve para cambios posteriores. Queda como sugerencia inicial.

## Decisiones (mías, para revisar)

- **D1.** `ChannelMapping.enabled` se conserva en el modelo y en el JSON. Ya no se edita en Mapeo: la columna
  «Activo» se quita. Los canales nuevos se crean con `enabled=True`. Un `enabled=False` heredado significa
  «no preseleccionado» en Transmisión, nunca «no existe».
- **D2.** Selección efectiva de una fuente:
  - Sin lista propia: los canales con `enabled=True`.
  - Con lista propia: exactamente esa lista, incluidos canales con `enabled=False` si el operador los marcó.
  - Un destino con lista propia restringe: intersección con la selección de la fuente.
- **D3.** La curva índice siempre va y no se puede desmarcar.
- **D4.** El log se crea con todas las curvas del perfil (`profile.channels`), tanto en `create_log` como en
  `LogFeeder.prepare`. El envío usa un perfil efectivo cuyos canales seleccionados quedan con `enabled=True`.
- **D5.** Si la lista propia de la fuente no coincide con ningún canal del perfil, el envío se bloquea con
  «Sin canales que enviar» y no se transmite el perfil completo.
- **D6.** Al guardar desde Transmisión: si la marca coincide exactamente con los canales `enabled=True`, se guarda
  lista vacía (sigue el perfil). Si no, se guarda la lista exacta.

## Límites y riesgos

- Un log creado antes de este cambio puede no tener curvas de canales que luego se marquen. Sigue
  bloqueándose con el mensaje actual de curvas faltantes; no se cambia.
- Al quitar la columna «Activo», un canal desactivado en un perfil viejo ya no se ve en Mapeo; se ve en
  Transmisión sin marcar.

## Verificación

- Pruebas unitarias del dominio (selección efectiva, intersección, mnemónico obsoleto).
- Pruebas de creación de log con todas las curvas.
- Pruebas de interfaz: la columna «Activo» no existe; Transmisión muestra todos los canales y guarda la regla D6.
- Suite completa en verde y render offscreen 1280×720, oscuro y claro.
