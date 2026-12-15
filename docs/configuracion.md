# Configuración

**Fecha:** 14 de diciembre de 2026 · **Estado:** En revisión

| Preferencia | Por omisión | Rango | Dónde aplica |
|---|---|---|---|
| URL y usuario del servidor | vacío | URL HTTPS | Se precargan en *Servidor WMLS* y se actualizan solos al conectar con éxito |
| Tiempo de espera por solicitud | 60 s | 5–600 s | Cada llamada WMLS, desde la siguiente conexión |
| Envío de lotes | 1000 ms | 250 ms–60 s | Fuentes WITS0, de inmediato |
| Reconexión TCP | 3 s | 1–300 s | Fuentes TCP cliente, al iniciarlas |
| Tema | Oscuro | Oscuro o claro | De inmediato |

- **El secreto de la cuenta nunca se guarda:** se pide en cada conexión. Lo verifican pruebas sobre `config.json`.
- **Archivos:** `config.json`, `audit.jsonl` y `audit-xml.jsonl` (XML de las operaciones que fallaron) viven en la carpeta de datos de la aplicación (`%APPDATA%` en Windows). El panel muestra la ruta y un botón para abrirla.
- **Compatibilidad:** un `config.json` anterior sin la sección `settings` carga los valores por omisión.
