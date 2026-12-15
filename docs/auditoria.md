# Auditoría

**Fecha:** 14 de diciembre de 2026 · **Estado:** En revisión

Registro local de todo lo que el cliente escribe en el servidor: altas, actualizaciones y borrados, hechos desde el panel *Servidor WMLS* o enviados desde las fuentes WITS0.

- **Cómo funciona:** una envoltura del puerto WMLS (`AuditingWmlsPort`) registra cada `AddToStore`, `UpdateInStore` y `DeleteFromStore` sin alterar la respuesta del servidor. Las lecturas no se registran.
- **También los fallos:** se registran los rechazos del servidor (código negativo) y los que no tuvieron respuesta por red o timeout (código 0, con la excepción en el mensaje).
- **Qué guarda:** hora local con desplazamiento, operación, objeto, UID de pozo y wellbore, detalle (filas, estaciones, intervalos o curva borrada), código y mensaje del servidor, duración en milisegundos y URL del servidor. Nunca guarda credenciales ni el XML completo.
- **Archivo:** `audit.jsonl` (JSON Lines) junto a `config.json`. Rota a los 10 MB y conserva 5 archivos anteriores. Una línea dañada no impide leer las demás.
- **Panel:** búsqueda, filtro por operación, "Solo errores" y exportación a CSV con las filas visibles. El CSV usa UTF-8 con BOM para que Excel respete los acentos.

**Verificado en vivo:** alta de pozo y wellbore, un rechazo `-409`, 5 lotes WITS0 (30 filas) y 3 borrados quedaron registrados en orden y en el archivo.
