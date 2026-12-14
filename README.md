# Sentinel WITSML Client v4

Cliente WMLS 1.4.1.1 para Sentinel RT&WS WITSML DataStore 1.0.3.

**Estado:** Fase 1. La capa de servicio cubre la API WMLS completa del DataStore; el panel PySide6 está pendiente.
Ver `docs/verificacion-api-datastore.md` para la cobertura y los defectos encontrados en el servidor.

## Alcance

- Solo WITSML 1.4.1.1 (sin 1.3.1.1).
- Objetos: `well`, `wellbore`, `log`, `mudLog`, `trajectory`.
- Licenciamiento: se implementa al final del proyecto.

## Reglas de borrado

Se borra de abajo hacia arriba: `log`, `mudLog`, `trajectory` → `wellbore` → `well`.
El DataStore rechaza con `-432` borrar un padre con dependientes, aunque GetCap declare `cascadedDelete=true`.

## Requisitos de escritura

- Al crear un log, el DataStore exige `<indexCurve>`; sin él responde `-409`.
- `wellbore`, `log`, `mudLog` y `trajectory` llevan `nameWell` (y `nameWellbore` en los hijos del wellbore), como exige el write schema.
- El borrado de estaciones de trayectoria está bloqueado contra DataStore 1.0.3 (borra la trayectoria completa).

## Desarrollo

```powershell
py -3.14 -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt
pytest
```

Las pruebas de esquema usan `WITSML_XSD_DIR`; las de integración usan `WMLS_URL`, `WMLS_USER`, `WMLS_PASS` y, para escribir, `WMLS_ALLOW_WRITES=1`. Sin esas variables se omiten.

Las dependencias de Python 3.14 se verifican en la Fase 1.
