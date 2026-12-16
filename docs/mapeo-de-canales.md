# Mapeo de canales

## Catálogo WITS

- **Estándar:** `features/channel_mapping/domain/wits_catalog.json` trae los 25 registros WITS: 1,031 canales, 892 sin contar los de reserva. Se genera con `tools/gen_wits_catalog.py` a partir de dos fuentes:
  - las tablas de la guía WITS de Erdos Miller;
  - el catálogo del usuario, cuyas descripciones en español revisadas tienen prioridad sobre la traducción automática.

  Las dos fuentes están en `docs/referencia/`.
- **Unidades:** las unidades WITS se traducen al diccionario WITSML 1.4.1.1. KDN (kilodecanewton) llega como `kdaN` y se envía en kN multiplicado por 10. Las unidades sin equivalente (moneda, por lingada, PHSF…) quedan vacías y con una nota.
- **El estándar manda.** Los códigos que el catálogo anterior tenía con otro significado se corrigieron. Por ejemplo, 0119 es TQX (no TIME) y 0208 es DMEA (no SPM1).
- **Extensiones del equipo:** se conservan declaradas como no estándar:
  - canales MPD 0156-0181;
  - tiempo del equipo en los códigos x99;
  - canales de reserva usados para otra medición (TRM, ECD, TEMP…).

  Cada código toma el mnemónico que usan más plantillas, y las alternativas se muestran en el tooltip.
- **Redefiniciones declaradas:** 0115 (ROP en m/h), 0138-0140 (Drill Doc) y 1210 (DBTM12). El tooltip avisa que no coinciden con WITS.
- **Tooltip del código:** en la tabla de canales y en el asistente dice qué es el código según WITS, sus unidades y cómo lo usa el equipo.

