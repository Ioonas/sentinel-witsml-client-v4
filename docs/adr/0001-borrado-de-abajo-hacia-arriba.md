# ADR 0001: Borrado de abajo hacia arriba

**Estado:** aceptada

## Contexto

GetCap del DataStore declara `cascadedDelete=true`. La cuenta de servicio `wcat` tiene el permiso de cascada. Aun así, borrar un pozo con ramas o dependientes responde `-432`.

## Decisión

El cliente siempre borra hijos antes que padres, sin depender de la cascada del servidor.

## Consecuencias

- El orden de borrado vive en `features/witsml_transmission/domain/models.py`.
- El spec debe documentar que GetCap declara `true` y el servidor rechaza el borrado de padres con dependientes.
