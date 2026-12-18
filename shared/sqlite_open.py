"""Abrir una base SQLite propia de la app sin que un archivo dañado impida abrir la aplicación."""
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional, Tuple


def open_or_set_aside(path: Path, schema: str) -> Tuple[sqlite3.Connection, Optional[Path]]:
    """
    Abre `path` (WAL) y crea el esquema. Si el archivo no es una base válida (corte de luz a mitad de una
    escritura, disco dañado), lo aparta como `<nombre>.corrupto-<fecha>` con sus -wal/-shm y empieza uno nuevo.
    Devuelve la conexión y la ruta apartada (None si no hizo falta).
    """
    def connect() -> sqlite3.Connection:
        db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        try:
            db.execute("pragma journal_mode=wal")
            db.execute("pragma synchronous=normal")
            db.executescript(schema)
            db.execute("pragma quick_check").fetchone()
        except sqlite3.DatabaseError:
            db.close()
            raise
        return db

    try:
        return connect(), None
    except sqlite3.DatabaseError:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        aside = path.with_name(f"{path.name}.corrupto-{stamp}")
        path.replace(aside)
        for suffix in ("-wal", "-shm"):
            extra = path.with_name(path.name + suffix)
            if extra.exists():
                extra.replace(aside.with_name(aside.name + suffix))
        return connect(), aside
