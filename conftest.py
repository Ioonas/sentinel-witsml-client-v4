"""Configuración de recolección de pytest en la raíz del repo.

legacy/ es la referencia de solo lectura del cliente viejo, y migracion/caracterizacion/ se ejecuta
desde esa carpeta (sus módulos usan los paquetes features/ y shared/ del cliente viejo). Ninguno
debe recogerse en la suite de v4.
"""
collect_ignore = ["legacy", "migracion/caracterizacion"]
