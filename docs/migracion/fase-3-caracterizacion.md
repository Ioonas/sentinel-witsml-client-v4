# Migración del cliente viejo · Fase 3: caracterización y prototipo TLS

**Estado:** En revisión · **Rama:** `migracion-cliente-viejo`

## A. Objetivo

Fijar el comportamiento actual de las funciones puras del cliente viejo antes de migrarlas, y validar con un prototipo que la huella TLS fijada por servidor funciona con certificados autofirmados reales.

## B. Componentes inspeccionados

- `legacy/sentinel-witslm-cliente/features/witsml_transmission/domain/soap_builder.py`
- `legacy/sentinel-witslm-cliente/features/channel_mapping/domain/catalogs.py`
- `legacy/sentinel-witslm-cliente/features/wits0_ingestion/domain/parser.py`
- `migracion/prototipos/tls_pin.py` (nuevo, en v4)

## C. Resultados

### Caracterización del cliente viejo

Se ejecuta desde la carpeta del cliente viejo, porque sus módulos importan `features` y `shared` como paquetes de nivel superior:

```
cd legacy/sentinel-witslm-cliente && python -m pytest ../../migracion/caracterizacion -q
```

Resultado real: **27 pasadas, 0 fallidas**.

| Área | Qué fija | Hallazgo |
|---|---|---|
| `sanitize_wits_value` | nulos, `nan`, `inf` → `-999.25`; ceros → `0`; texto no numérico se conserva | El texto no numérico llega sin sanear al llamador; en el XML se escapa con `_escape_text`, así que no hay inyección. |
| Escape XML | `_escape_text` y `_escape_attr` | Correcto. |
| `format_witsml_datetime` | fecha naive → `-06:00`; UTC → convertida a `-06:00` | **C:** zona horaria fija para todo el cliente, no la del equipo. Confirmar si es intencional. |
| Esquemas | `RN` → 1.4.1.1, otro valor → 1.3.1.1 | La rama 1.3.1.1 se elimina en la migración (Q2). |
| `sanitize_mnemonic` | `/` prohibido, vacío rechazado | Correcto. |
| `is_time_channel` | `0119` es canal de tiempo | Correcto. |
| `Wits0Parser` | decodifica `&&`/`!!`, rellena códigos a cuatro dígitos | **Q:** un código de tres dígitos con espacio (`110 `) no se normaliza. |
| `Wits0Parser` | códigos repetidos | **Q:** el último valor sobrescribe al anterior sin aviso. |

### Prototipo de huella TLS fijada

Se ejecuta en v4:

```
python -m pytest migracion/prototipos -q
```

Resultado real: **5 pasadas, 0 fallidas**, con certificados autofirmados generados por la prueba y servidor HTTPS local.

| Caso | Resultado |
|---|---|
| Preflight: la huella leída coincide con el SHA-256 del certificado del servidor | ✔ |
| Contexto fijado acepta al servidor con el certificado fijado | ✔ |
| Contexto fijado rechaza un servidor con otro certificado | ✔ (`SSLCertVerificationError`) |
| Contexto fijado rechaza un nombre de host distinto | ✔ |
| Certificado cambiado: la comparación pide confirmar otra vez | ✔ (`cambiado`) |

**Diseño validado:** el certificado fijado es el único ancla de confianza. No hace falta un callback de verificación, que la biblioteca estándar no ofrece. El certificado debe tener `BasicConstraints(ca=True)` para funcionar como ancla; los certificados autofirmados de campo habituales lo cumplen, y el flujo de alta debe rechazar los que no lo tengan.

## D. Decisiones propuestas

1. **Caracterización fuera de la suite de v4:** `legacy/` y `migracion/caracterizacion/` se excluyen de la recolección en `conftest.py`. Justificación: sus módulos chocan con los paquetes de v4 si se cargan en el mismo proceso.
2. **Prototipo en `migracion/prototipos/`** antes de tocar los adaptadores. Justificación: valida el diseño de S1 sin cambiar el cliente viejo.
3. **Q (parser)** y **C (zona horaria)** se registran como hallazgos; no se corrigen en la caracterización, porque cambiarlos altera el comportamiento.

## E. Cambios

- `migracion/caracterizacion/` (3 archivos, 27 pruebas)
- `migracion/prototipos/` (`tls_pin.py` y `test_tls_pin.py`, 5 pruebas)
- `conftest.py` en la raíz (exclusión de recolección)

## F. Pruebas y limitaciones

- Las pruebas de caracterización verifican el comportamiento, no la corrección. Si el cliente viejo tiene errores, quedan fijados hasta decidir cambiarlos.
- El prototipo TLS no está integrado en `httpx` ni en el adaptador SOAP todavía; eso es la Fase 4.
- No hay una prueba que demuestre que el contexto fijado rechaza un certificado con la misma huella pero distinta cadena. No aplica con certificados autofirmados, pero conviene documentarlo.
- No se verificó la carpeta `tests/` local del cliente viejo (Q2 de P-25).

## G. Riesgos pendientes

- La zona horaria fija puede no coincidir con los datos de algunos servidores.
- El parser puede perder datos si un equipo manda códigos repetidos o cortos.

## H. Criterios de aceptación de la Fase 3

- Caracterización del cliente viejo en verde desde su carpeta: **cumplido (27/27)**.
- Prototipo TLS en verde con los casos de rechazo: **cumplido (5/5)**.
- Documento aprobado por el usuario: **pendiente**.

## I. Decisión requerida

- ¿Se mantiene la zona horaria fija (-06:00) o se usa la del equipo?
- ¿Se corrigen en la Fase 4 los dos hallazgos del parser (códigos cortos y repetidos), o se conservan como están?
