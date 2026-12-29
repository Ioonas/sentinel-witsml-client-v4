# Orden del flujo en la barra lateral: diseño (lote 6)

**Estado:** Pendiente de aprobación (2026-12-29).

## Intención
La barra lateral debe seguir el orden en que el dato viaja: entra por una fuente, se mapea, se transmite y se audita. Hoy el primer destino es Servidor WMLS y Fuentes WITS0 queda en tercer lugar. El operador que empieza una jornada debe encontrar primero la fuente.

## Orden propuesto
1. Fuentes WITS0
2. Mapeo de canales
3. Transmisión
4. Auditoría
5. Servidor WMLS
6. Configuración

La página **Sistema** del cliente viejo queda para el final del trabajo de licencias (SLA), no en este lote.

## Revisión de atajos
- **Ctrl+1 a Ctrl+6** siguen el orden de la barra. El número coincide con la posición de izquierda a derecha en el flujo: Ctrl+1 entra, Ctrl+3 transmite, Ctrl+4 audita.
- **Ctrl+5 (Servidor WMLS)** y **Ctrl+6 (Configuración)** son los menos frecuentes, y quedan al final: la mano no necesita ir a números altos durante la operación.
- **Ctrl+7 a Ctrl+9** quedan libres para secciones futuras.
- No hay colisión con los atajos existentes: Ctrl+K, Ctrl+Q, Ctrl+, Ctrl+F, Ctrl+S, Ctrl+N, F5, F1 y Ctrl+Shift+I/D/R.
- Teclados sin fila numérica superior: no lo he comprobado con teclado real; la paleta Ctrl+K sirve como respaldo para cualquier sección.
- **Cambio para quien ya usaba v4:** Ctrl+1 pasa de Servidor WMLS a Fuentes WITS0. Propuesta: mencionarlo en la guía F1 y en la nota de la versión.

## Alcance del cambio
- `main.py`: orden de la lista `sections`. Las búsquedas por nombre (`index("Transmisión")`, `index("Mapeo de canales")`, `index("Configuración")`) no dependen de la posición, así que no cambian.
- `ui/main_window.py`: los atajos y la paleta siguen el orden de la barra; no hay código nuevo.
- Pruebas: `tests/ui/test_wits0_panels.py` fija el orden actual; se actualiza al nuevo orden. `tests/ui/test_commands.py` se revisa para que el atajo de Configuración siga siendo el de su posición.

## Comportamiento sin cambios
- Al abrir, si hay fuentes configuradas, la app sigue abriendo en Transmisión.
- La guía F1 y la paleta Ctrl+K se actualizan solas con el orden nuevo.

## Pruebas
- Orden de la barra igual al propuesto.
- Ctrl+1 a Ctrl+6 abren la sección correspondiente.
- Ctrl+5 abre Servidor WMLS y Ctrl+6 abre Configuración.
- La apertura inicial sigue en Transmisión cuando hay fuentes.
- Suite completa en verde, y capturas 1280×720 de la barra lateral.

## Fuera de alcance
- Pestañas superiores (opción 2 descartada).
- Contexto compartido de fuente (lote 7).
- Página Sistema (al final).
