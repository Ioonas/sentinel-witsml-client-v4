# Sentinel WITSML Client v4

Cliente WMLS 1.4.1.1 para Sentinel RT&WS WITSML DataStore 1.0.3.

**Estado:** estructura inicial. La interfaz y la integración con el servidor llegan en la Fase 1.

## Alcance

- Solo WITSML 1.4.1.1 (sin 1.3.1.1).
- Objetos: `well`, `wellbore`, `log`, `mudLog`, `trajectory`.
- Licenciamiento: se implementa al final del proyecto.

## Reglas de borrado

Se borra de abajo hacia arriba: `log`, `mudLog`, `trajectory` → `wellbore` → `well`.
El DataStore rechaza con `-432` borrar un padre con dependientes, aunque GetCap declare `cascadedDelete=true`.

## Requisitos de log

Al crear un log, el DataStore exige el elemento `<indexCurve>`. Sin él responde `-409`.

## Desarrollo

```powershell
py -3.14 -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt
pytest
```

Las dependencias de Python 3.14 se verifican en la Fase 1.
