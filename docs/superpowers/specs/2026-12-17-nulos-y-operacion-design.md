# Nulos WITS y correcciones de la operación simulada

**Estado:** aprobado por el usuario el 2026-12-17. Indicó: «los datos no llegan con una unidad específica…; las unidades que se convierten deben ser de la misma magnitud; revisa la carpeta Docs e investiga cómo se deben tratar los datos nulos; trata de probar las soluciones óptimas para el resto».

## Investigación de nulos (carpeta Docs)

- **WITSML Store API 1.4.1.1:**
  - §6.7.4: el servidor trata un valor igual al `nullValue` como dos comas seguidas.
  - Apéndice (log): sin `nullValue`, el nulo es la cadena vacía.
  - §5 (rangos): los nulos no cuentan para el rango de una columna.
  - Un NaN se convierte en nulo.
- **Ejemplos de WITSML (devkit):** los logs declaran `<nullValue>-999.25</nullValue>` en el log y en cada curva.
- **Especificación del DataStore 1.0.3:** guarda los nulos explícitos; un nulo explícito es distinto de una curva omitida.
- **Cliente anterior:** dejaba -999.25 intacto (sin convertir), pero lo enviaba como número y sin declarar `nullValue`.

## Decisiones

1. Un nulo (-999.25, vacío, NaN, infinito o texto que no es número) no se convierte ni se le suma offset, y se envía como celda vacía, válida en cualquier log. Los logs que crea la app declaran `nullValue` -999.25. Un índice nulo no produce fila.
2. Las unidades del perfil son las de registro (los datos WITS0 no traen unidad). La conversión es opcional y solo entre unidades de la misma magnitud. Las plantillas no cambian.
3. Correcciones de la operación simulada:
   - TIME como índice por tiempo;
   - 401 en Auditoría;
   - -452 explicado y corregible con unidades propias por destino, convirtiendo la cola;
   - revisión de unidades antes de enviar;
   - filas no enviadas a la vista y en Auditoría;
   - rango válido por canal;
   - una conexión compartida por equipo;
   - «Solo con datos» sin canales nulos;
   - valor en vivo de cualquier fuente;
   - filas con error marcadas en Mapeo.
