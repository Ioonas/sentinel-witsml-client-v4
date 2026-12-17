# Unidades, calibración y bloqueo de perfiles en transmisión

**Estado:** aprobado por el usuario el 2026-12-17, con las respuestas a la página de Notion «Unidades, calibración y revisión de interfaz».

## Intención

Hoy cada canal del perfil tiene `valor × factor + desplazamiento`. Esos dos números mezclan la conversión de unidad con la calibración, y el perfil no dice en qué unidad llega el dato. El cliente viejo separaba las dos cosas, pero pedía el offset con una unidad equivocada.

## Decisiones del usuario

1. **Orden:** unidad que llega → unidad convertida (si aplica) → offset. El offset se suma en la unidad que se envía.
2. **Calibración:** solo offset, sin ganancia.
3. **Perfiles en transmisión:** no se pueden cambiar mientras una transmisión que los usa está recibiendo. Tampoco se puede cambiar qué perfil usa esa transmisión.
4. **Paleta del texto adjunto:** descartada. Se queda Industrial Slate.
5. **Barra de estado global:** todavía no.

## Diseño

**Modelo.** `ChannelMapping` gana `source_unit` («Llega en»; vacío = igual a `unit`). `unit` es «Se envía en» y `offset` es la calibración en esa unidad. `factor` queda solo como herencia y vale 1 en todo perfil nuevo.

**Valor enviado.**
`enviar = convertir(crudo × factor_heredado, source_unit → unit) + offset`
- Si la conversión no existe o divide entre cero, la celda va vacía (nulo).
- Nunca se envía un valor sin convertir.

**Conversiones.**
- **Compatibilidad (corrección del usuario, 2026-12-17):** solo entre unidades compatibles, como el cliente anterior. Deben tener la misma base SI y medir la misma magnitud (clase de cantidad). No hay recíprocas.
- Se incluyen las afines del diccionario WITSML más las unidades solo de origen (kdaN).
- Las funciones son `convert(value, src, dst)`, `can_convert`, `relation(src, dst)` (texto «1 kPa = 0.145038 psi») y `sources_for(dst)`, más `compatible` y `same_base`.

**Migración, sin cambiar lo que se transmite.** Un canal con factor ≠ 1 se compara contra las conversiones hacia su unidad, empezando por la unidad del catálogo de su código.
- Si alguna coincide (la misma pendiente), se guarda como `source_unit` y el offset se ajusta para que el resultado sea idéntico.
- Si ninguna coincide, el factor se conserva como heredado y el perfil avisa. El diálogo de unidad permite quitarlo.

**Importación de perfiles del cliente viejo.** El viejo convertía desde la unidad de catálogo del código físico y sumaba el offset antes de convertir.
- Se importa con `source_unit` = esa unidad y el offset pasado a la unidad de envío (offset × pendiente).
- Antes se importaba sin conversión, así que los valores salían en la unidad del sensor con la etiqueta de la otra.

**Re-enrutamiento.** La «Unidad de origen» de una ruta reemplaza la `source_unit` del canal. El offset del perfil se conserva, porque ahora está en la unidad de envío.

**Asistente.** Su «Calibración» pasa a ser el offset en la unidad destino. El canal resultante lleva `source_unit`, sin factor.

**Licencia.** Un canal con `source_unit ≠ unit` requiere `UOM_CONVERSION`.

**Interfaz de Mapeo.**
- **Columnas:** Activo, Código, Mnemónico, Llega en, Se envía en, Offset, Descripción.
- **«Unidad y offset…»** (botón, doble clic en las columnas de unidad u offset, y menú contextual). Abre un diálogo con:
  - Llega en y Se envía en;
  - la relación;
  - el valor actual de la trama (el de alguna fuente que use el perfil) y el que se enviaría;
  - el offset con la unidad de envío como sufijo;
  - la regla «Valor enviado = convertir(valor) + offset»;
  - quitar el factor heredado, si lo hay.
- **Perfil bloqueado:** una franja dice qué transmisión lo usa y que hay que detenerla. Todo el editor queda de solo lectura; Duplicar y Exportar siguen disponibles.

**Controlador.**
- `profile_locked_by(name)` devuelve las fuentes recibiendo que usan el perfil.
- `put_profile` y `delete_profile` lanzan `ValueError` si el perfil está bloqueado.
- `set_profile` también la lanza si la fuente está recibiendo.

**Transmisión.** El selector de perfil se deshabilita mientras la fuente recibe y explica por qué en su tooltip.

## Fuera de alcance

Barra de estado global, paleta nueva, colores de sintaxis XML, repintado agrupado y separar los paneles en componentes.
