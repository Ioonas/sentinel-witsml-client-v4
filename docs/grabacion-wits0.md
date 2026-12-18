# Grabación WITS0 y flujo de trabajo

**Fecha:** 18 de diciembre de 2026 · **Estado:** En revisión · Diseño: `docs/superpowers/specs/2026-12-18-grabacion-wits0-y-flujo-design.md`

Los datos WITS0 llegan como códigos sin unidad y sin mapear. Antes, lo que llegaba mientras una fuente solo monitoreaba se perdía: la cola en disco solo guarda filas ya mapeadas de un destino. Ahora toda fuente en marcha **graba lo que llega**, tal cual, para mapearlo y enviarlo después.

## Dos caminos

| Recibir primero | Configurar primero |
|---|---|
| 1. Fuente → **Iniciar**: recibe y graba | 1. Servidor (con contraseña) |
| 2. Perfil: el asistente propone los códigos que llegan | 2. Perfil desde una plantilla |
| 3. Servidor y destino | 3. Fuente (toma el único perfil) y destino |
| 4. **Transmitir…**: desde ahora o desde lo grabado | 4. **Iniciar**: recibe, graba y transmite |

La guía «Cómo transmitir» explica los dos caminos; se muestra una vez después de instalar y se abre con «?» en Transmisión o «¿Cómo funciona?» en Primeros pasos.

## Qué se graba

- Cada trama completa, con su hora de llegada (UTC), los pares código→valor y la línea cruda. Las tramas de prueba no.
- En `grabacion-wits0.db` (SQLite WAL, bloques gzip), junto a la cola en disco.
- Retención: 14 días y 2048 MB por omisión (Configuración › Grabación WITS0). Se depura cada hora; al pasar del tamaño se borra lo más viejo.
- Si el disco falla, se deja de grabar, queda «Grabación fallida» en Auditoría una vez y la tarjeta Fuente lo dice. La recepción y el envío siguen.

## Transmitir sin cortar la recepción

- Con la fuente recibiendo, **Transmitir…** agrega los destinos al vuelo: la conexión con el equipo no se reinicia.
- El diálogo ofrece «Solo desde ahora» o «También lo grabado desde [fecha y hora]» (por omisión, lo de hoy) y dice cuántas tramas son.
- Lo grabado pasa por el perfil, las rutas y las unidades actuales del destino, en orden de llegada, por tandas de 2000 por segundo, antes de lo que va llegando. El corte es el instante de pulsar Transmitir: nada se envía dos veces.
- **Dejar de transmitir** deja de enviar y sigue grabando. Para recuperar un hueco, Transmitir… desde la hora del corte.
- Auditoría: «Envío de lo grabado», «Lo grabado, enviado» y, si se detiene antes de terminar, «Envío de lo grabado detenido» (lo no enviado sigue grabado).
- Mientras una fuente solo recibe, su perfil se puede elegir y editar; se bloquea solo mientras transmite.

## Tarjeta Fuente › Opciones

- **Reanudar al abrir la aplicación** (activado por omisión).
- **Exportar lo grabado…**: texto con la hora de llegada y cada trama cruda.
- **Borrar lo grabado…**: pide confirmación y queda en Auditoría.

## Repaso

En un log de profundidad, las filas que no avanzan (repaso) y las tramas sin profundidad van a un log por tiempo `<log>-repaso` del mismo pozo y wellbore: índice TIME (hora de llegada), la profundidad como curva y los mismos canales. Se crea al necesitarlo, usa la cola en disco y su fallo no frena al log principal. Destinos muestra «N · M al repaso». Ver `docs/transmision.md`.

## Validación

- 761 pruebas sin conexión pasan (47 se omiten).
- Operación simulada `op2` (28 casos, todos pasan): grabar sin perfil, mapear con la fuente recibiendo, transmitir lo grabado sin duplicados, repaso, recuperar un hueco, servidor caído durante el envío de lo grabado, contraseña rechazada, fallo del disco, reanudar al abrir, detener a mano, exportar y borrar.
- Sin probar contra el servidor real: falta `WMLS_PASS` en la sesión.
