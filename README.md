# Sentinel WITSML Client v4

Cliente WMLS 1.4.1.1 para Sentinel RT&WS WITSML DataStore 1.0.3.

**Estado:** Fase 1. La capa de servicio cubre la API WMLS completa del DataStore. El panel *Servidor WMLS* funciona como explorador de archivos del servidor (ruta, Atrás/Adelante/Arriba, filtro, menú contextual y descarga a CSV; ver `docs/explorador-servidor.md`), dibuja logs, trayectorias y mudLogs en la pestaña Vista (`docs/visor-de-objetos.md`) y permite conectar, explorar `well → wellbore → log / trayectoria / mudLog`, ver resumen y XML, crear y editar pozos y wellbores; crear log (profundidad o tiempo), trayectoria y mudLog con datos pegados desde Excel o CSV; agregar filas, estaciones o intervalos; borrar filas por rango, una curva, estaciones o intervalos; renombrar; y borrar objetos de abajo hacia arriba. Los datos que exige cada objeto están en `docs/datos-de-creacion.md`.

Los paneles *Fuentes WITS0* y *Mapeo de canales* reciben datos WITS nivel 0 por TCP, UDP o serie y los envían a un log del servidor en tiempo real (`docs/wits0-y-mapeo.md`). Para puertos serie instala `pyserial`.

El panel *Auditoría* registra cada escritura en el servidor, incluidos los fallos (`docs/auditoria.md`). El panel *Configuración* guarda las preferencias (`docs/configuracion.md`).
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

## Ejecutar

```powershell
python main.py
```

El secreto de la cuenta de servicio no se guarda: se borra del formulario al conectar. Las fechas se muestran en la zona horaria del equipo.

## Desarrollo

```powershell
py -3.14 -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt
pytest
```

Las pruebas de esquema usan `WITSML_XSD_DIR`; las de integración usan `WMLS_URL`, `WMLS_USER`, `WMLS_PASS` y, para escribir, `WMLS_ALLOW_WRITES=1`. Sin esas variables se omiten.

Las dependencias de Python 3.14 se verifican en la Fase 1.

Íconos: Lucide (licencia ISC), en `assets/icons/` con su licencia.
