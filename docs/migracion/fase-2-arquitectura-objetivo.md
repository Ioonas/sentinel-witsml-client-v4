# Migración del cliente viejo · Fase 2: arquitectura objetivo

**Estado:** En revisión · **Rama:** `migracion-cliente-viejo` · **Fuente de verdad:** `legacy/sentinel-witslm-cliente/` (solo lectura)

## A. Objetivo

Definir la estructura hacia la que se migra el cliente viejo dentro de v4, el mapa de dependencias entre módulos y los puertos que aíslan el dominio de la interfaz, de la red y del licenciamiento. Sin cambios de código en esta fase.

## B. Componentes inspeccionados

- `legacy/sentinel-witslm-cliente/features/` (3 módulos: `channel_mapping`, `wits0_ingestion`, `witsml_transmission`)
- `legacy/sentinel-witslm-cliente/shared/` (`licensing`, `security`, `domain`, `presentation`)
- `legacy/sentinel-witslm-cliente/config/database.py` y `main.py`
- Adaptadores de red: `features/witsml_transmission/adapters/httpx_transport.py`, `soap_requests_transport.py`
- Documentación de `Docs/`: WITSML 1.4.1 API, WITSML 1.4.1.1 Data Schema, PWLS v4.0 (Store API), Energistics Unit of Measure v1.01, DWO+WITSML 1.4.1.1

## C. Hallazgos que condicionan la arquitectura

| ID | Gravedad | Hallazgo | Consecuencia en el diseño |
|---|---|---|---|
| S1 | B | `verify_tls=False` desactiva la verificación de certificado (`CERT_NONE`) en dos adaptadores. | Puerto de conexión segura con dos adaptadores: verificación estándar y huella fijada por servidor (decisión aprobada). |
| S2 | B | El parser SOAP cae a `ElementTree` sin protección si falta `defusedxml`. | El adaptador XML falla cerrado: sin `defusedxml` no hay parseo de respuestas. |
| S3 | C | `hash()` de Python en la clave de caché de clientes HTTP. | Clave de caché por identificador de servidor, sin contraseña. |
| Q1 | B | No hay carpeta `tests/` en el repo (`/tests` está en `.gitignore`). | Pruebas de caracterización en Fase 3 antes de cualquier migración. |
| Q2 | B | WMLS 1.3.1.1 en `soap_builder.py` y `witsml_server_card.py`. | Solo 1.4.1.1 en el dominio WITSML; lo demás se elimina. |
| Q3 | B | El licenciamiento toca 26 archivos. | Puerto de licencias único; los módulos solo llaman a `permite(modulo)`. |

## D. Arquitectura objetivo

Se sigue la estructura de v4, que ya cumple las reglas del protocolo:

```
features/<capacidad>/
  domain/        reglas puras: mapeo, unidades, códigos WITS, modelo WITSML 1.4.1.1
  application/   casos de uso: transmitir, auditar, validar; reciben puertos por constructor
  adapters/      implementaciones: SQLite, SOAP/HTTP, serie, TCP/UDP, archivos
  presentation/  paneles Qt; consumen casos de uso, no adaptadores
shared/
  licensing/     puerto LicenseGate; adaptador AlwaysAllow (hoy) y adaptador SLA (después)
  security/      puerto SecretStore (DPAPI) y puerto TlsPolicy (verificación o huella)
```

### Puertos propuestos

| Puerto | Responsabilidad | Adaptadores |
|---|---|---|
| `LicenseGate.permite(modulo) -> bool` | Decide si un módulo está habilitado | `AlwaysAllow` (ahora), `SlaLicenseGate` (después) |
| `SecretStore` | Guardar y leer credenciales | DPAPI (Windows); `MemorySecretStore` (pruebas) |
| `TlsPolicy` | Decidir si un certificado se acepta para un servidor | Verificación estándar; huella fijada por servidor |
| `WmlsPort` | Llamadas WMLS 1.4.1.1 (get/add/update/delete) | SOAP/HTTP; `FakeWmls` (pruebas) |
| `ProfileRepository`, `AuditRepository` | Persistencia de perfiles y auditoría | SQLite |
| `Transport` (WITS0) | Recepción de tramas | TCP, UDP, serie |

### Mapa de dependencias

- `domain` no importa PySide6, sqlite3, httpx, lxml ni `shared.licensing`.
- `application` solo importa `domain` y puertos.
- `adapters` implementan puertos; ningún módulo importa otro módulo a su `adapters`.
- `presentation` importa `application` y `shared`, nunca `adapters` directamente.
- Un test AST automatiza estas reglas (`tests/architecture/`), como pide el procedimiento del repo viejo.

## E. Decisiones propuestas

1. **Licencias:** `LicenseGate` con `AlwaysAllow` como único adaptador en esta migración. El diálogo de activación, `hardware.py` y `license.lic` se retiran. Justificación: el SLA aún no existe y no debe bloquear la migración.
2. **TLS:** verificación estándar por defecto; la huella fijada es la única excepción, configurada por servidor (decisión aprobada). Justificación: evita desactivar la verificación para todo el cliente.
3. **Python 3.14** como objetivo, según la decisión del usuario. Justificación: v4 hoy usa 3.13; la migración de versión se valida con las pruebas antes de cambiar la base.
4. **Sin reescritura:** cada funcionalidad se migra con sus pruebas de caracterización primero.

## F. Riesgos y pruebas

| Riesgo | Mitigación |
|---|---|
| El callback de huella no está en la biblioteca estándar | Prototipo con servidor TLS autofirmado local en Fase 3; si falla, plan B documentado (verificación de huella tras el apretón de manos). |
| Migrar sin pruebas cambia el comportamiento | Caracterización de mapeo, transmisión y SOAP antes de mover código. |
| Retirar licencias deja rutas muertas | Búsqueda automatizada de `shared.licensing` después de cada lote. |
| Python 3.14 cambia dependencias | Verificar `requirements.txt` en el entorno objetivo antes de cerrar la Fase 4. |

## G. Pendiente

- Aprobación de este diseño antes de la Fase 3 (caracterización).
- Confirmar si la carpeta `tests/` local del cliente viejo existe fuera del repo; si existe, se incorpora a la caracterización.

## H. Criterios de aceptación de la Fase 2

- Documento aprobado por el usuario.
- Rama `migracion-cliente-viejo` con `legacy/` de solo lectura y sin secretos.
- Ningún cambio de código de funcionalidad en esta fase.
