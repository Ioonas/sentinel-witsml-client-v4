# Mapeo de canales

## Catálogo WITS

- **Estándar:** `features/channel_mapping/domain/wits_catalog.json` trae los 25 registros WITS: 1,031 canales, 892 sin contar los de reserva. Se genera con `tools/gen_wits_catalog.py` a partir de dos fuentes:
  - las tablas de la guía WITS de Erdos Miller;
  - el catálogo del usuario, cuyas descripciones en español revisadas tienen prioridad sobre la traducción automática.

  Las dos fuentes están en `docs/referencia/`.
- **Unidades:** las unidades WITS se traducen al diccionario WITSML 1.4.1.1. KDN (kilodecanewton) llega como `kdaN` y se envía en kN multiplicado por 10. Las unidades sin equivalente (moneda, por lingada, PHSF…) quedan vacías y con una nota.
- **El estándar manda.** Los códigos que el catálogo anterior tenía con otro significado se corrigieron. Por ejemplo, 0119 es TQX (no TIME) y 0208 es DMEA (no SPM1).
- **Extensiones del equipo:** se conservan declaradas como no estándar:
  - canales MPD 0156-0181;
  - tiempo del equipo en los códigos x99;
  - canales de reserva usados para otra medición (TRM, ECD, TEMP…).

  Cada código toma el mnemónico que usan más plantillas, y las alternativas se muestran en el tooltip.
- **Redefiniciones declaradas:** 0115 (ROP en m/h), 0138-0140 (Drill Doc) y 1210 (DBTM12). El tooltip avisa que no coinciden con WITS.
- **Tooltip del código:** en la tabla de canales y en el asistente dice qué es el código según WITS, sus unidades y cómo lo usa el equipo.


## Unidades y calibración

Cada canal sigue la regla **llega en → se envía en → offset**:

`valor enviado = convertir(valor que llega, «Llega en» → «Se envía en») + offset`

- **Llega en:** unidad en la que el equipo manda el dato. Al escribir un código, se propone la del catálogo WITS (por ejemplo, `kdaN` para WOBA). Vacío significa que llega en la misma unidad que se envía.
- **Se envía en:** unidad de la curva en el servidor, del diccionario WITSML 1.4.1.1.
- **Offset:** la calibración. Se suma después de convertir y está en la unidad que se envía, como dice la etiqueta. No hay factor de ganancia.
- **Solo entre unidades compatibles.** Como en el cliente anterior, las dos unidades deben tener la misma unidad base SI del diccionario; no hay conversiones recíprocas, así que `min/m` no se convierte a `m/h`. Además deben medir la misma magnitud (clase de cantidad del diccionario). Por eso no se convierten entre sí:
  - `N.m` y `Btu` (momento de fuerza y energía);
  - `%` y `ppm`;
  - `degC` y `ddegC` (temperatura y diferencia de temperatura).

  Las listas solo ofrecen unidades compatibles; una incompatible escrita a mano es un error del perfil.
- **Valores imposibles:** si la conversión no es posible, la celda se envía vacía (nulo). Nunca se envía el valor sin convertir.
- **«Unidad y offset…»** (botón, doble clic en esas columnas o menú contextual) muestra:
  - la relación («1 kPa = 0.145038 psi»; si el factor es muy chico se escribe al revés: «1 psi = 6894.76 Pa»);
  - el valor actual de una fuente que use el perfil y el que se enviaría;
  - la regla de cálculo.
  Solo acepta unidades convertibles.
- **Licencia:** convertir requiere el módulo `uom_conversion`.

**Perfiles anteriores.** Un canal con factor se migra al cargarlo si el factor es exactamente una conversión conocida (por ejemplo ×6.894757 = psi → kPa). Se guardan «Llega en» y el offset equivalente, así que lo transmitido no cambia. Si no coincide, el factor queda como «heredado»: el perfil avisa y «Unidad y offset…» permite quitarlo.

**Importar del cliente anterior.** El cliente anterior convertía desde la unidad de su catálogo para el código físico y sumaba el offset antes de convertir. Al importar:
- «Llega en» es esa unidad;
- el offset se pasa a la unidad de envío (offset × pendiente), así que se transmite lo mismo.

Se importan sin conversión y con una nota:
- las conversiones que el cliente anterior no podía hacer (enviaba nulos);
- las que hacía entre magnitudes distintas con la misma base.

**Re-enrutamiento.** La «Unidad de origen» de una ruta reemplaza «Llega en» para ese equipo. El offset del perfil se conserva.

## Nulos

WITS0 marca un dato ausente con `-999.25`. Según el Store API 1.4.1.1:
- un valor sin dato va como el `nullValue` de la curva o, si no hay, como celda vacía;
- el servidor trata igual un valor que coincide con el `nullValue` que dos comas seguidas;
- los nulos no cuentan para el rango de la curva.

El DataStore de Sentinel guarda los nulos explícitos.

Por eso:
- `-999.25` (escrito como sea), vacío, NaN, infinito o texto que no es número son **nulo**;
- un nulo **nunca se convierte ni se le suma offset**;
- se envía como **celda vacía**, que es nulo en cualquier log, aunque lo haya creado otro y declare otro `nullValue`;
- un índice nulo no produce fila;
- los logs que crea la app declaran `<nullValue>-999.25</nullValue>` en el log y en cada curva, como los ejemplos de WITSML;
- «Solo con datos» deja fuera los canales que solo traen nulos y las tendencias no los grafican.

## Rango válido

Opcional por canal, en «Unidad y offset…». Es el mínimo y el máximo del valor enviado, en la unidad «Se envía en». Un valor fuera del rango (sensor dañado, trama cortada) se envía como nulo y se cuenta en Transmisión. Atrapa valores imposibles, como una presión negativa, pero no uno plausible y equivocado.

## Índice por tiempo

Al cambiar el tipo de índice, el nombre por omisión cambia con él: DMEA con Profundidad y TIME con Tiempo. Un nombre escrito por el operador se respeta. Un perfil por tiempo con nombre de curva de profundidad (DMEA, DBTM…) recibe un aviso.

## Perfiles en uso

Mientras una transmisión que usa el perfil está recibiendo, el perfil no se puede cambiar ni eliminar. Una franja dice qué transmisión lo usa, el editor queda de solo lectura y «Duplicar» sigue disponible. En Transmisión, el selector de perfil se deshabilita mientras la fuente recibe. El controlador también lo impide (`profile_locked_by`).
