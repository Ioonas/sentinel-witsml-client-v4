# Módulos de licencia (preparación para el SLA)

**Estado:** En revisión. La integración con Sentinel License Authority se hace al final.

`shared/licensing.py` define los módulos con los identificadores del ecosistema (propuesta técnica, inventario de licencias) y una puerta (`LicenseGate.allows(módulo)`). La app usa una sola puerta, `Wits0Controller.gate`, compartida con los paneles. Por omisión es `AllowAllGate`: hoy nada se bloquea.

| Módulo | Dónde se consulta | Sin el módulo |
|---|---|---|
| `core` | — (base) | — |
| `serial` | Diálogo de fuente y arranque de fuentes | Transporte serie deshabilitado; una fuente serie no arranca y muestra el motivo |
| `multi_server` | Diálogo de fuente y arranque | No se puede agregar un segundo destino; una fuente con varios destinos no arranca |
| `trajectory` | Panel Servidor WMLS, «Nuevo → Trayectoria» | Acción deshabilitada con tooltip |
| `reporting` | Auditoría, «Exportar CSV…» | Botón deshabilitado con tooltip |
| `uom_conversion` | Asistente de mapeo, unidad destino | No se puede cambiar la unidad de un canal con unidad de origen |
| `advanced_routing` | Reglas de perfil y asistente | Un sensor que alimenta varias curvas pasa de advertencia a error |

Los controles se deshabilitan con un tooltip que nombra el módulo; no se ocultan.

**Para la fase SLA:** implementar una `LicenseGate` que lea los módulos del lease validado y asignarla a `Wits0Controller.gate` antes de construir los paneles (`main.build_window`). `FixedGate(módulos)` sirve para pruebas y como base.
