# Auditoría

**Fecha:** 14 de diciembre de 2026 · **Estado:** En revisión

Registro local de todo lo que el cliente escribe en el servidor: altas, actualizaciones y borrados, hechos desde el panel *Servidor WMLS* o enviados desde las fuentes WITS0.

- **Cómo funciona:** una envoltura del puerto WMLS (`AuditingWmlsPort`) registra cada `AddToStore`, `UpdateInStore` y `DeleteFromStore` sin alterar la respuesta del servidor. Las lecturas no se registran.
- **También los fallos:** se registran los rechazos del servidor (código negativo) y los que no tuvieron respuesta por red o timeout (código 0, con la excepción en el mensaje).
- **Qué guarda de cada operación:**
  - hora local con desplazamiento, operación, objeto, nombre, UID de pozo y wellbore;
  - detalle: filas, estaciones, intervalos o curva borrada;
  - código y mensaje del servidor;
  - duración en milisegundos y URL del servidor;
  - desde la fase 5, además:
    - el **ID de correlación** (`x-correlation-id`) que devuelve el DataStore;
    - el código HTTP y el `OptionsIn`;
    - los tamaños enviado y recibido;
    - el **rango enviado**: primer y último índice del log, md de la trayectoria o intervalos del mudLog;
    - los mnemónicos de las curvas.

  Nunca guarda credenciales, cabeceras ni valores de curvas.
- **XML solo de los errores:** el XML enviado (`XMLin` y `OptionsIn`) y la respuesta tal cual se guardan solo cuando la operación falla, en `audit-xml.jsonl`. Eso incluye los rechazos WMLS, el SOAP Fault, el HTTP 4xx/5xx, que puede traer el HTML de un proxy, y la falta de respuesta, caso en que se guarda el error de red. Es un archivo aparte que rota a los 20 MB y conserva 5 anteriores, para que el XML nunca desplace el historial. De las operaciones correctas no se guarda el XML (decisión del 15-dic-2026).
- **Archivo:** `audit.jsonl` (JSON Lines) junto a `config.json`. Rota a los 10 MB y conserva 5 archivos anteriores. Una línea dañada no impide leer las demás.
- **Panel:** búsqueda (también por ID de correlación), filtro por operación, «Solo errores» y exportación a CSV con las filas visibles. El CSV usa UTF-8 con BOM para que Excel respete los acentos; incluye la correlación completa, el HTTP, el rango, las curvas, el `OptionsIn` y los tamaños.
- **Detalle de la operación:** se abre con doble clic o con «Ver detalle».
  - La ficha muestra el resultado destacado, qué se envió y cómo fue el intercambio. El ID de correlación se copia con un botón, para buscar la misma operación en la auditoría del DataStore.
  - En los errores hay pestañas «Enviado» y «Respuesta» con buscar, Copiar y «Guardar XML…». Si el lote tiene más de 40 filas, la vista muestra las primeras y últimas 20; el archivo guardado va completo.
  - Si el XML de un error ya rotó, la ficha lo dice.

**Verificado en vivo:**
- Alta de pozo y wellbore, un rechazo `-409`, 5 lotes WITS0 (30 filas) y 3 borrados quedaron registrados en orden y en el archivo.
- Fase 5 (`tests/integration/test_live_audit.py`): la alta correcta trae su ID de correlación y no deja XML; el rechazo `-409` guarda lo enviado y la respuesta con su propio ID.

## Compresión por antigüedad

- Al abrir la app y cada 24 h, las operaciones más viejas que los días configurados (Configuración › Cola de transmisión › «Comprimir la auditoría después de», 7 por defecto) pasan a `audit-AAAA-MM.jsonl.gz`. El XML de los errores pasa a `audit-xml-AAAA-MM.jsonl.gz`.
- Los `.gz` no se borran solos.
- Primero se escribe el `.gz` y después el archivo vivo: un corte a medias puede repetir una línea en el `.gz`, nunca perderla. Las líneas ilegibles se quedan en el archivo vivo.
- En el panel, «Incluir historial comprimido» carga también lo comprimido. El detalle de un error encuentra su XML también en los `.gz`.

## Eventos de la cola de transmisión

Los cambios de nivel de la cola en disco y las decisiones sobre lotes rechazados también quedan aquí: «Cola en aviso», «Cola alta», «Cola crítica», «Cola normal», «Lote a cuarentena» y «Filas descartadas». Ver `docs/cola-de-transmision.md`.

## Cómo corregirlo

El detalle de un error del servidor («Ver detalle y corregir…») incluye la sección «Cómo corregirlo», con la explicación, los hallazgos y las correcciones con vista previa y reenvío confirmado. Ver `docs/correccion-de-errores.md`.


## Eventos agregados (17-dic-2026)

- **Contraseña rechazada / aceptada:** un destino que recibe 401/403 y su recuperación.
- **Filas no enviadas:** al detener una transmisión, por destino. Cuenta las filas de repaso, las tramas sin índice y los valores fuera de rango.

## Eventos agregados (18-dic-2026)

- **Envío de lo grabado / Lo grabado, enviado / Envío de lo grabado detenido:** transmitir desde lo grabado (cuántas tramas y de qué hora a qué hora).
- **Grabación fallida** (aviso): el disco no permitió grabar; la transmisión sigue.
- **Grabación borrada** (aviso): alguien borró lo grabado de una fuente.
- **Reanudada al abrir / No se pudo reanudar** (aviso): al abrir la app, con el motivo.
- **Filas no enviadas** también cada hora mientras transmite, si cambió («resumen horario»).
