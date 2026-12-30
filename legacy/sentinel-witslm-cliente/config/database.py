"""
config/database.py
Gestor centralizado de persistencia relacional SQLite.
Totalmente normalizado, con integridad referencial, ├¡ndices de alto rendimiento y optimizaci├│n I/O.
"""
import os
import sqlite3
import datetime
import json
import logging
from contextlib import contextmanager
from typing import List, Dict, Any, Tuple, Optional, Iterator

from shared.security.credentials import (
    CredentialStorageError,
    protect_secret,
    unprotect_secret,
)

logger = logging.getLogger("Sentinel-Witsml.Database")


def _safe_int(value: Any, default: int) -> int:
    """Convierte a entero sin romper el guardado ante valores como 'COM3' o vacíos."""
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _safe_bytesize(value: Any, default: int = 8) -> int:
    parsed = _safe_int(value, default)
    return parsed if parsed in (5, 6, 7, 8) else default


def _safe_stopbits(value: Any, default: int = 1) -> int:
    parsed = _safe_int(value, default)
    return parsed if parsed in (1, 2) else default


def _connection_port_and_serial(data: Dict[str, Any]) -> Tuple[int, str]:
    """
    Separa el puerto TCP del nombre de puerto serie. Las versiones anteriores
    guardaban 'COM3' en la columna entera `port`, lo que impedía persistir.
    """
    raw_port = data.get("port")
    serial_port = str(data.get("serial_port") or "").strip()

    if not serial_port:
        try:
            int(raw_port)
        except (TypeError, ValueError):
            serial_port = str(raw_port or "").strip()

    port_value = _safe_int(raw_port, 1153)
    if port_value <= 0:
        port_value = 1153
    return port_value, serial_port or "COM1"


def _target_password(row: Dict[str, Any]) -> str:
    """
    Lee la contraseña de un target WITSML. Prefiere la columna cifrada y
    mantiene compatibilidad de lectura con la columna heredada.
    """
    encrypted = str(row.get("password_enc") or "")
    legacy = str(row.get("password") or "")
    if encrypted:
        try:
            return unprotect_secret(encrypted)
        except CredentialStorageError:
            logger.warning(
                "No se pudo descifrar la credencial WITSML del target %s.",
                row.get("id"),
            )
    return legacy


class DatabaseManager:
    """
    Gestor de base de datos SQLite optimizado para adquisici├│n en tiempo real.
    Implementa modo WAL, mmap, cach├⌐ en RAM, UPSERTs at├│micos y migraciones DDL seguras.
    """
    def __init__(self, db_path: Optional[str] = None):
        if db_path is None:
            base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            self.db_path = os.path.join(base_dir, "sentinel_store.db")
        else:
            self.db_path = db_path

        self._init_db()

    @contextmanager
    def get_db_connection(self) -> Iterator[sqlite3.Connection]:
        """
        Retorna una conexión configurada para alto rendimiento concurrente.

        Se usa como context manager para garantizar commit/rollback y cierre del
        descriptor incluso si una operación falla.
        """
        conn = sqlite3.connect(self.db_path, timeout=20.0)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA journal_mode = WAL;")
            conn.execute("PRAGMA foreign_keys = ON;")
            conn.execute("PRAGMA synchronous = NORMAL;")
            conn.execute("PRAGMA temp_store = MEMORY;")
            conn.execute("PRAGMA cache_size = -64000;")       # 64 MB de caché
            conn.execute("PRAGMA mmap_size = 268435456;")     # 256 MB de Memory-Mapped I/O
            conn.execute("PRAGMA busy_timeout = 10000;")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def get_connection(self, conn_id: Optional[int] = None):
        """
        Compatibilidad de API:
        - ``get_connection()`` devuelve el context manager de conexión cruda.
        - ``get_connection(id)`` devuelve la fila de una conexión WITS0.
        """
        if conn_id is None:
            return self.get_db_connection()
        with self.get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM wits0_connections WHERE id = ?", (conn_id,))
            row = cursor.fetchone()
            return dict(row) if row else None

    def _init_db(self):
        """Inicializa esquemas normalizados, ├¡ndices y migraciones autom├íticas."""
        # Configuraci├│n de modo WAL a nivel de base de datos (una sola vez)
        init_conn = sqlite3.connect(self.db_path, timeout=20.0)
        init_conn.execute("PRAGMA journal_mode = WAL;")
        init_conn.close()

        with self.get_db_connection() as conn:
            cursor = conn.cursor()

            # -------------------------------------------------------------
            # 1. TABLA: wits0_connections (Interfaces de Entrada)
            # -------------------------------------------------------------
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS wits0_connections (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    type TEXT NOT NULL,
                    host TEXT DEFAULT '127.0.0.1',
                    port INTEGER DEFAULT 1153,
                    bind_host TEXT DEFAULT '0.0.0.0',
                    serial_port TEXT DEFAULT 'COM1',
                    baudrate INTEGER DEFAULT 9600,
                    parity TEXT DEFAULT 'N',
                    bytesize INTEGER DEFAULT 8,
                    stopbits INTEGER DEFAULT 1,
                    status TEXT DEFAULT 'Detenido',
                    is_active INTEGER DEFAULT 0
                )
            """)

            # -------------------------------------------------------------
            # 2. TABLA: connection_tabs (Pesta├▒as Operativas)
            # -------------------------------------------------------------
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS connection_tabs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    connection_id INTEGER NOT NULL,
                    tab_name TEXT NOT NULL,
                    tab_order INTEGER DEFAULT 0,
                    FOREIGN KEY (connection_id) REFERENCES wits0_connections(id) ON DELETE CASCADE,
                    UNIQUE(connection_id, tab_name)
                )
            """)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_conn_tabs ON connection_tabs(connection_id, tab_order)")

            # -------------------------------------------------------------
            # 3. TABLA: channel_mappings (Mapeo de Canales WITS0 -> WITSML)
            # -------------------------------------------------------------
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS channel_mappings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    connection_id INTEGER NOT NULL,
                    tab_name TEXT NOT NULL DEFAULT 'General',
                    raw_mnemonic TEXT NOT NULL,
                    source_raw_mnemonic TEXT,
                    witsml_channel TEXT NOT NULL,
                    uom TEXT NOT NULL DEFAULT 'unitless',
                    description TEXT,
                    offset REAL NOT NULL DEFAULT 0.0,
                    is_index INTEGER NOT NULL DEFAULT 0,
                    depth_index TEXT NOT NULL DEFAULT 'Not Present',
                    time_index TEXT NOT NULL DEFAULT 'Not Present',
                    enabled INTEGER NOT NULL DEFAULT 1,
                    FOREIGN KEY (connection_id) REFERENCES wits0_connections(id) ON DELETE CASCADE,
                    UNIQUE(connection_id, tab_name, raw_mnemonic)
                )
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_mappings_lookup 
                ON channel_mappings(connection_id, tab_name, raw_mnemonic)
            """)

            # -------------------------------------------------------------
            # 4. TABLAS NORMALIZADAS: witsml_profiles & witsml_profile_targets
            # -------------------------------------------------------------
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS witsml_profiles (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    tab_name TEXT NOT NULL DEFAULT 'General',
                    timezone TEXT DEFAULT 'America/Mexico_City',
                    selected_channels_json TEXT DEFAULT '[]',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS witsml_profile_targets (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    profile_id INTEGER NOT NULL,
                    target_key TEXT NOT NULL,           -- 'primary', 'secondary', 'internal'
                    enabled INTEGER NOT NULL DEFAULT 1,
                    server_type TEXT NOT NULL DEFAULT 'RN',
                    ssl_version TEXT NOT NULL DEFAULT 'TLS v1.2',
                    verify_tls INTEGER NOT NULL DEFAULT 1,
                    offset REAL NOT NULL DEFAULT 0.0,
                    inherit_offset INTEGER NOT NULL DEFAULT 0,
                    url TEXT NOT NULL DEFAULT '',
                    username TEXT DEFAULT '',
                    password TEXT DEFAULT '',
                    password_enc TEXT DEFAULT '',
                    uid_well TEXT DEFAULT '',
                    name_well TEXT DEFAULT '',
                    uid_wellbore TEXT DEFAULT '',
                    name_wellbore TEXT DEFAULT '',
                    uid_log TEXT DEFAULT '',
                    name_log TEXT DEFAULT '',
                    uid_trajectory TEXT DEFAULT '',
                    name_trajectory TEXT DEFAULT '',
                    FOREIGN KEY (profile_id) REFERENCES witsml_profiles(id) ON DELETE CASCADE,
                    UNIQUE(profile_id, target_key)
                )
            """)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_profile_targets ON witsml_profile_targets(profile_id, target_key)")

            # -------------------------------------------------------------
            # 5. TABLA: telemetry_buffer (B├║fer Transaccional de Salida)
            # -------------------------------------------------------------
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS telemetry_buffer (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    config_id INTEGER NOT NULL,
                    index_val REAL NOT NULL,
                    row_data_json TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'Pending',
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (config_id) REFERENCES witsml_profiles(id) ON DELETE CASCADE
                )
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_buffer_status_config 
                ON telemetry_buffer(config_id, status, id ASC)
            """)

            # -------------------------------------------------------------
            # 6. TABLA: witsml_audit_log (Registro Circular de Sobres SOAP)
            # -------------------------------------------------------------
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS witsml_audit_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    connection_id INTEGER,
                    target_server TEXT NOT NULL,
                    timestamp_utc TEXT NOT NULL,
                    operation TEXT NOT NULL,
                    result_code INTEGER NOT NULL,
                    latency_ms REAL NOT NULL,
                    summary_msg TEXT,
                    request_xml TEXT,
                    response_xml TEXT
                )
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_audit_prune 
                ON witsml_audit_log(connection_id, target_server, id DESC)
            """)

            # La versión concurrente del esquema usó status_code/summary/
            # request_soap/response_soap/created_at. El código de auditoría
            # restaurado usa el contrato histórico. Se migra sin perder filas.
            cursor.execute("PRAGMA table_info(witsml_audit_log)")
            audit_cols = [r[1] for r in cursor.fetchall()]
            if "status_code" in audit_cols and "result_code" not in audit_cols:
                cursor.execute("ALTER TABLE witsml_audit_log RENAME TO _legacy_audit_log")
                cursor.execute("""
                    CREATE TABLE witsml_audit_log (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        connection_id INTEGER,
                        target_server TEXT NOT NULL,
                        timestamp_utc TEXT NOT NULL,
                        operation TEXT NOT NULL,
                        result_code INTEGER NOT NULL,
                        latency_ms REAL NOT NULL,
                        summary_msg TEXT,
                        request_xml TEXT,
                        response_xml TEXT
                    )
                """)
                cursor.execute("""
                    INSERT INTO witsml_audit_log (
                        connection_id, target_server, timestamp_utc, operation,
                        result_code, latency_ms, summary_msg, request_xml, response_xml
                    )
                    SELECT
                        connection_id,
                        target_server,
                        COALESCE(created_at, ''),
                        'WMLS_UpdateInStore',
                        COALESCE(status_code, 0),
                        COALESCE(latency_ms, 0),
                        COALESCE(summary, ''),
                        COALESCE(request_soap, ''),
                        COALESCE(response_soap, '')
                    FROM _legacy_audit_log
                """)
                cursor.execute("DROP TABLE _legacy_audit_log")
                cursor.execute("""
                    CREATE INDEX IF NOT EXISTS idx_audit_prune
                    ON witsml_audit_log(connection_id, target_server, id DESC)
                """)

            # El esquema concurrente no declaró la unicidad lógica que usa el
            # UPSERT de mapeos. Se deduplica conservando el registro más nuevo.
            cursor.execute("""
                DELETE FROM channel_mappings
                WHERE id NOT IN (
                    SELECT MAX(id) FROM channel_mappings
                    GROUP BY connection_id, tab_name, raw_mnemonic
                )
            """)
            cursor.execute("""
                CREATE UNIQUE INDEX IF NOT EXISTS uq_channel_mappings_scope
                ON channel_mappings(connection_id, tab_name, raw_mnemonic)
            """)

            # Ejecutar migraci├│n autom├ítica de datos si existe la tabla legada desnormalizada
            self._migrate_legacy_witsml_configs(cursor)

            # Migraciones incrementales para bases creadas por versiones previas.
            cursor.execute("PRAGMA table_info(wits0_connections)")
            connection_cols = [r[1] for r in cursor.fetchall()]
            if connection_cols and "bytesize" not in connection_cols:
                cursor.execute(
                    "ALTER TABLE wits0_connections "
                    "ADD COLUMN bytesize INTEGER NOT NULL DEFAULT 8"
                )
            if connection_cols and "stopbits" not in connection_cols:
                cursor.execute(
                    "ALTER TABLE wits0_connections "
                    "ADD COLUMN stopbits INTEGER NOT NULL DEFAULT 1"
                )

            cursor.execute("PRAGMA table_info(witsml_profile_targets)")
            target_cols = [r[1] for r in cursor.fetchall()]
            target_migrations = {
                "verify_tls": "INTEGER NOT NULL DEFAULT 1",
                "password_enc": "TEXT DEFAULT ''",
                "name_log": "TEXT DEFAULT ''",
                "uid_trajectory": "TEXT DEFAULT ''",
                "name_trajectory": "TEXT DEFAULT ''",
            }
            for column, ddl in target_migrations.items():
                if target_cols and column not in target_cols:
                    cursor.execute(
                        f"ALTER TABLE witsml_profile_targets ADD COLUMN {column} {ddl}"
                    )

            # Cifra contraseñas heredadas en texto plano con DPAPI. Si el
            # runtime no puede cifrar, se conservan para no perder acceso.
            self._migrate_witsml_credentials(cursor)

            conn.commit()

    def _migrate_witsml_credentials(self, cursor: sqlite3.Cursor) -> None:
        """Cifra contraseñas WITSML heredadas y limpia la columna en claro."""
        cursor.execute(
            "SELECT id, password, password_enc FROM witsml_profile_targets"
        )
        migrated = 0
        for raw_row in cursor.fetchall():
            row = dict(raw_row)
            legacy = str(row.get("password") or "")
            encrypted = str(row.get("password_enc") or "")

            if legacy and not encrypted:
                try:
                    encrypted = protect_secret(legacy)
                except CredentialStorageError:
                    logger.warning(
                        "No se pudo cifrar la credencial WITSML heredada del target %s; "
                        "se conserva el valor existente.",
                        row.get("id"),
                    )
                    continue
                cursor.execute(
                    "UPDATE witsml_profile_targets "
                    "SET password = '', password_enc = ? WHERE id = ?",
                    (encrypted, row.get("id")),
                )
                migrated += 1
            elif encrypted and legacy:
                # Verifica el blob antes de borrar el respaldo en texto plano.
                try:
                    unprotect_secret(encrypted)
                except CredentialStorageError:
                    continue
                cursor.execute(
                    "UPDATE witsml_profile_targets SET password = '' WHERE id = ?",
                    (row.get("id"),),
                )

        if migrated:
            logger.info(
                "Se cifraron %s credenciales WITSML heredadas con DPAPI.", migrated
            )

    def _migrate_legacy_witsml_configs(self, cursor: sqlite3.Cursor):
        """Migra autom├íticamente los datos de la tabla legada 'witsml_configs' si existe."""
        cursor.execute("PRAGMA table_info(witsml_configs)")
        cols = [r[1] for r in cursor.fetchall()]
        if not cols:
            return  # No hay tabla legada que migrar

        logger.info("Migrando datos de la tabla legada witsml_configs a esquema normalizado...")
        cursor.execute("SELECT * FROM witsml_configs")
        rows = cursor.fetchall()

        for r in rows:
            d = dict(r)
            p_name = d.get('name', 'Entorno Migrado')

            # Insertar o ignorar en witsml_profiles
            cursor.execute("""
                INSERT OR IGNORE INTO witsml_profiles (id, name, tab_name, timezone, selected_channels_json)
                VALUES (?, ?, ?, ?, ?)
            """, (
                d.get('id'), p_name, d.get('tab_name', 'General'),
                d.get('timezone', 'America/Mexico_City'), d.get('selected_channels_json', '[]')
            ))
            profile_id = d.get('id')

            # 1. Target Primario
            cursor.execute("""
                INSERT OR REPLACE INTO witsml_profile_targets (
                    profile_id, target_key, enabled, server_type, ssl_version, offset, inherit_offset,
                    url, username, password, uid_well, name_well, uid_wellbore, name_wellbore, uid_log
                ) VALUES (?, 'primary', 1, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                profile_id, d.get('server_type', 'RN'), d.get('ssl_version', 'TLS v1.2'),
                float(d.get('offset', 0.0) or 0.0), d.get('url', ''), d.get('username', ''),
                d.get('password', ''), d.get('uid_well', ''), d.get('name_well', ''),
                d.get('uid_wellbore', ''), d.get('name_wellbore', ''), d.get('uid_log', '')
            ))

            # 2. Target Secundario
            cursor.execute("""
                INSERT OR REPLACE INTO witsml_profile_targets (
                    profile_id, target_key, enabled, server_type, ssl_version, offset, inherit_offset,
                    url, username, password, uid_well, name_well, uid_wellbore, name_wellbore, uid_log
                ) VALUES (?, 'secondary', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                profile_id, int(d.get('enable_secondary', 0)), d.get('sec_server_type', 'RN'),
                d.get('sec_ssl_version', 'TLS v1.2'), float(d.get('sec_offset', 0.0) or 0.0),
                int(d.get('sec_inherit_offset', 1)), d.get('sec_url', ''), d.get('sec_user', ''),
                d.get('sec_pass', ''), d.get('sec_uid_well', ''), d.get('sec_name_well', ''),
                d.get('sec_uid_wellbore', ''), d.get('sec_name_wellbore', ''), d.get('sec_uid_log', '')
            ))

            # 3. Target Interno
            cursor.execute("""
                INSERT OR REPLACE INTO witsml_profile_targets (
                    profile_id, target_key, enabled, server_type, ssl_version, offset, inherit_offset,
                    url, username, password, uid_well, name_well, uid_wellbore, name_wellbore, uid_log
                ) VALUES (?, 'internal', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                profile_id, int(d.get('enable_internal', 0)), d.get('int_server_type', 'RN'),
                d.get('int_ssl_version', 'TLS v1.2'), float(d.get('int_offset', 0.0) or 0.0),
                int(d.get('int_inherit_offset', 1)), d.get('int_url', ''), d.get('int_user', ''),
                d.get('int_pass', ''), d.get('int_uid_well', ''), d.get('int_name_well', ''),
                d.get('int_uid_wellbore', ''), d.get('int_name_wellbore', ''), d.get('int_uid_log', '')
            ))

        # Renombrar tabla antigua como respaldo seguro
        try:
            cursor.execute("ALTER TABLE witsml_configs RENAME TO _legacy_witsml_configs_backup")
        except Exception:
            pass

    # =========================================================================
    # OPERACIONES CRUD: wits0_connections
    # =========================================================================

    def get_connections(self) -> List[Dict[str, Any]]:
        with self.get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM wits0_connections ORDER BY id ASC")
            return [dict(row) for row in cursor.fetchall()]

    def get_connection_by_id(self, conn_id: int) -> Optional[Dict[str, Any]]:
        return self.get_connection(conn_id)

    def add_connection(self, data: Dict[str, Any]) -> int:
        c_type = data.get('type') or data.get('conn_type') or 'TCP/IP Cliente'
        port_value, serial_port = _connection_port_and_serial(data)
        with self.get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO wits0_connections (
                    name, type, host, port, bind_host, serial_port, baudrate,
                    parity, bytesize, stopbits, is_active
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                data.get('name', 'Nueva Conexión'),
                c_type,
                data.get('host', '127.0.0.1'),
                port_value,
                data.get('bind_host', '0.0.0.0'),
                serial_port,
                _safe_int(data.get('baudrate'), 9600),
                data.get('parity', 'N'),
                _safe_bytesize(data.get('bytesize')),
                _safe_stopbits(data.get('stopbits')),
                _safe_int(data.get('is_active'), 0)
            ))
            conn.commit()
            return cursor.lastrowid

    def update_connection(self, conn_id: int, data: Dict[str, Any]):
        c_type = data.get('type') or data.get('conn_type') or 'TCP/IP Cliente'
        port_value, serial_port = _connection_port_and_serial(data)
        with self.get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE wits0_connections SET
                    name = ?, type = ?, host = ?, port = ?, bind_host = ?,
                    serial_port = ?, baudrate = ?, parity = ?,
                    bytesize = ?, stopbits = ?
                WHERE id = ?
            """, (
                data.get('name', ''), c_type, data.get('host', '127.0.0.1'),
                port_value, data.get('bind_host', '0.0.0.0'),
                serial_port, _safe_int(data.get('baudrate'), 9600),
                data.get('parity', 'N'),
                _safe_bytesize(data.get('bytesize')),
                _safe_stopbits(data.get('stopbits')),
                conn_id
            ))
            conn.commit()

    def save_connection(self, data: Dict[str, Any]) -> int:
        conn_id = data.get('id')
        if conn_id and self.get_connection(conn_id):
            self.update_connection(conn_id, data)
            return conn_id
        return self.add_connection(data)

    def delete_connection(self, conn_id: int):
        with self.get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM wits0_connections WHERE id = ?", (conn_id,))
            conn.commit()

    def update_connection_status(self, conn_id: int, status: str, is_active: bool):
        with self.get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE wits0_connections 
                SET status = ?, is_active = ? 
                WHERE id = ?
            """, (status, 1 if is_active else 0, conn_id))
            conn.commit()

    # =========================================================================
    # OPERACIONES CRUD: witsml_profiles & witsml_profile_targets
    # (Mantiene exactamente la misma firma y estructura de dict para compatibilidad)
    # =========================================================================

    def get_witsml_configs(self) -> List[Dict[str, Any]]:
        """Consulta los entornos normalizados y los proyecta al formato plano esperado."""
        with self.get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM witsml_profiles ORDER BY id ASC")
            profiles = [dict(r) for r in cursor.fetchall()]

            results = []
            for p in profiles:
                p_id = p['id']
                cursor.execute("SELECT * FROM witsml_profile_targets WHERE profile_id = ?", (p_id,))
                targets = {t['target_key']: dict(t) for t in cursor.fetchall()}

                prim = targets.get('primary', {})
                sec = targets.get('secondary', {})
                intl = targets.get('internal', {})

                try:
                    channels = json.loads(p.get('selected_channels_json', '[]'))
                except Exception:
                    channels = []

                flat_dict = {
                    'id': p_id,
                    'name': p['name'],
                    'tab_name': p.get('tab_name', 'General'),
                    'timezone': p.get('timezone', 'America/Mexico_City'),
                    'selected_channels': channels,
                    'selected_channels_json': p.get('selected_channels_json', '[]'),

                    # Primario
                    'server_type': prim.get('server_type', 'RN'),
                    'ssl_version': prim.get('ssl_version', 'TLS v1.2'),
                    'verify_tls': int(prim.get('verify_tls', 1)),
                    'offset': float(prim.get('offset', 0.0) or 0.0),
                    'url': prim.get('url', ''),
                    'username': prim.get('username', ''),
                    'password': _target_password(prim),
                    'uid_well': prim.get('uid_well', ''),
                    'name_well': prim.get('name_well', ''),
                    'uid_wellbore': prim.get('uid_wellbore', ''),
                    'name_wellbore': prim.get('name_wellbore', ''),
                    'uid_log': prim.get('uid_log', ''),
                    'name_log': prim.get('name_log', ''),
                    'log_uid': prim.get('uid_log', ''),
                    'log_name': prim.get('name_log', ''),
                    'uid_trajectory': prim.get('uid_trajectory', ''),
                    'name_trajectory': prim.get('name_trajectory', ''),

                    # Secundario
                    'enable_secondary': int(sec.get('enabled', 0)),
                    'sec_server_type': sec.get('server_type', 'RN'),
                    'sec_ssl_version': sec.get('ssl_version', 'TLS v1.2'),
                    'sec_verify_tls': int(sec.get('verify_tls', 1)),
                    'sec_offset': float(sec.get('offset', 0.0) or 0.0),
                    'sec_inherit_offset': int(sec.get('inherit_offset', 1)),
                    'sec_url': sec.get('url', ''),
                    'sec_user': sec.get('username', ''),
                    'sec_pass': _target_password(sec),
                    'sec_uid_well': sec.get('uid_well', ''),
                    'sec_name_well': sec.get('name_well', ''),
                    'sec_uid_wellbore': sec.get('uid_wellbore', ''),
                    'sec_name_wellbore': sec.get('name_wellbore', ''),
                    'sec_uid_log': sec.get('uid_log', ''),
                    'sec_name_log': sec.get('name_log', ''),
                    'sec_log_uid': sec.get('uid_log', ''),
                    'sec_log_name': sec.get('name_log', ''),
                    'sec_uid_trajectory': sec.get('uid_trajectory', ''),
                    'sec_name_trajectory': sec.get('name_trajectory', ''),

                    # Interno
                    'enable_internal': int(intl.get('enabled', 0)),
                    'int_server_type': intl.get('server_type', 'RN'),
                    'int_ssl_version': intl.get('ssl_version', 'TLS v1.2'),
                    'int_verify_tls': int(intl.get('verify_tls', 1)),
                    'int_offset': float(intl.get('offset', 0.0) or 0.0),
                    'int_inherit_offset': intl.get('inherit_offset', 1),
                    'int_url': intl.get('url', ''),
                    'int_user': intl.get('username', ''),
                    'int_pass': _target_password(intl),
                    'int_uid_well': intl.get('uid_well', ''),
                    'int_name_well': intl.get('name_well', ''),
                    'int_uid_wellbore': intl.get('uid_wellbore', ''),
                    'int_name_wellbore': intl.get('name_wellbore', ''),
                    'int_uid_log': intl.get('uid_log', ''),
                    'int_name_log': intl.get('name_log', ''),
                    'int_log_uid': intl.get('uid_log', ''),
                    'int_log_name': intl.get('name_log', ''),
                    'int_uid_trajectory': intl.get('uid_trajectory', ''),
                    'int_name_trajectory': intl.get('name_trajectory', '')
                }
                results.append(flat_dict)

            return results

    def add_witsml_config(self, data: Dict[str, Any]) -> int:
        channels_json = json.dumps(data.get('selected_channels', []))
        with self.get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO witsml_profiles (name, tab_name, timezone, selected_channels_json)
                VALUES (?, ?, ?, ?)
            """, (
                data['name'], data.get('tab_name', 'General'),
                data.get('timezone', 'America/Mexico_City'), channels_json
            ))
            profile_id = cursor.lastrowid

            # Inserci├│n de targets normalizados
            self._save_profile_target(cursor, profile_id, 'primary', 1, data.get('server_type', 'RN'),
                                     data.get('ssl_version', 'TLS v1.2'), float(data.get('offset', 0.0) or 0.0), 0,
                                     data.get('url', ''), data.get('username', ''), data.get('password', ''),
                                     data.get('uid_well', ''), data.get('name_well', ''), data.get('uid_wellbore', ''),
                                     data.get('name_wellbore', ''), data.get('uid_log', ''),
                                     int(data.get('verify_tls', 1)), data.get('name_log', ''),
                                     data.get('uid_trajectory', ''), data.get('name_trajectory', ''))

            self._save_profile_target(cursor, profile_id, 'secondary', int(data.get('enable_secondary', 0)),
                                     data.get('sec_server_type', 'RN'), data.get('sec_ssl_version', 'TLS v1.2'),
                                     float(data.get('sec_offset', 0.0) or 0.0), int(data.get('sec_inherit_offset', 1)),
                                     data.get('sec_url', ''), data.get('sec_user', ''), data.get('sec_pass', ''),
                                     data.get('sec_uid_well', ''), data.get('sec_name_well', ''),
                                     data.get('sec_uid_wellbore', ''), data.get('sec_name_wellbore', ''),
                                     data.get('sec_uid_log', ''),
                                     int(data.get('sec_verify_tls', 1)), data.get('sec_name_log', ''),
                                     data.get('sec_uid_trajectory', ''), data.get('sec_name_trajectory', ''))

            self._save_profile_target(cursor, profile_id, 'internal', int(data.get('enable_internal', 0)),
                                     data.get('int_server_type', 'RN'), data.get('int_ssl_version', 'TLS v1.2'),
                                     float(data.get('int_offset', 0.0) or 0.0), int(data.get('int_inherit_offset', 1)),
                                     data.get('int_url', ''), data.get('int_user', ''), data.get('int_pass', ''),
                                     data.get('int_uid_well', ''), data.get('int_name_well', ''),
                                     data.get('int_uid_wellbore', ''), data.get('int_name_wellbore', ''),
                                     data.get('int_uid_log', ''),
                                     int(data.get('int_verify_tls', 1)), data.get('int_name_log', ''),
                                     data.get('int_uid_trajectory', ''), data.get('int_name_trajectory', ''))

            conn.commit()
            return profile_id

    def update_witsml_config(self, config_id: int, data: Dict[str, Any]):
        channels_json = json.dumps(data.get('selected_channels', [])) if 'selected_channels' in data else None
        now_ts = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%d %H:%M:%S')

        with self.get_db_connection() as conn:
            cursor = conn.cursor()

            # Actualizar perfil base
            if channels_json:
                cursor.execute("""
                    UPDATE witsml_profiles SET
                        name = ?, tab_name = ?, selected_channels_json = ?, updated_at = ?
                    WHERE id = ?
                """, (data.get('name', ''), data.get('tab_name', 'General'), channels_json, now_ts, config_id))
            else:
                cursor.execute("""
                    UPDATE witsml_profiles SET
                        name = ?, tab_name = ?, updated_at = ?
                    WHERE id = ?
                """, (data.get('name', ''), data.get('tab_name', 'General'), now_ts, config_id))

            # Actualizar o insertar targets de forma at├│mica (UPSERT)
            self._save_profile_target(cursor, config_id, 'primary', 1, data.get('server_type', 'RN'),
                                     data.get('ssl_version', 'TLS v1.2'), float(data.get('offset', 0.0) or 0.0), 0,
                                     data.get('url', ''), data.get('username', ''), data.get('password', ''),
                                     data.get('uid_well', ''), data.get('name_well', ''), data.get('uid_wellbore', ''),
                                     data.get('name_wellbore', ''), data.get('uid_log', ''),
                                     int(data.get('verify_tls', 1)), data.get('name_log', ''),
                                     data.get('uid_trajectory', ''), data.get('name_trajectory', ''))

            self._save_profile_target(cursor, config_id, 'secondary', int(data.get('enable_secondary', 0)),
                                     data.get('sec_server_type', 'RN'), data.get('sec_ssl_version', 'TLS v1.2'),
                                     float(data.get('sec_offset', 0.0) or 0.0), int(data.get('sec_inherit_offset', 1)),
                                     data.get('sec_url', ''), data.get('sec_user', ''), data.get('sec_pass', ''),
                                     data.get('sec_uid_well', ''), data.get('sec_name_well', ''),
                                     data.get('sec_uid_wellbore', ''), data.get('sec_name_wellbore', ''),
                                     data.get('sec_uid_log', ''),
                                     int(data.get('sec_verify_tls', 1)), data.get('sec_name_log', ''),
                                     data.get('sec_uid_trajectory', ''), data.get('sec_name_trajectory', ''))

            self._save_profile_target(cursor, config_id, 'internal', int(data.get('enable_internal', 0)),
                                     data.get('int_server_type', 'RN'), data.get('int_ssl_version', 'TLS v1.2'),
                                     float(data.get('int_offset', 0.0) or 0.0), int(data.get('int_inherit_offset', 1)),
                                     data.get('int_url', ''), data.get('int_user', ''), data.get('int_pass', ''),
                                     data.get('int_uid_well', ''), data.get('int_name_well', ''),
                                     data.get('int_uid_wellbore', ''), data.get('int_name_wellbore', ''),
                                     data.get('int_uid_log', ''),
                                     int(data.get('int_verify_tls', 1)), data.get('int_name_log', ''),
                                     data.get('int_uid_trajectory', ''), data.get('int_name_trajectory', ''))

            conn.commit()

    @staticmethod
    def _save_profile_target(cursor: sqlite3.Cursor, profile_id: int, target_key: str, enabled: int,
                             server_type: str, ssl_version: str, offset: float, inherit_offset: int,
                             url: str, user: str, password: str, uid_w: str, name_w: str,
                             uid_wb: str, name_wb: str, uid_l: str, verify_tls: int = 1,
                             name_l: str = "", uid_traj: str = "", name_traj: str = ""):
        # Nunca se persiste la contraseña en claro. La columna heredada se
        # mantiene vacía y se conserva solo para compatibilidad de lectura.
        protected_password = protect_secret(password)
        cursor.execute("""
            INSERT INTO witsml_profile_targets (
                profile_id, target_key, enabled, server_type, ssl_version, verify_tls,
                offset, inherit_offset, url, username, password, password_enc,
                uid_well, name_well, uid_wellbore, name_wellbore, uid_log,
                name_log, uid_trajectory, name_trajectory
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(profile_id, target_key) DO UPDATE SET
                enabled = excluded.enabled,
                server_type = excluded.server_type,
                ssl_version = excluded.ssl_version,
                verify_tls = excluded.verify_tls,
                offset = excluded.offset,
                inherit_offset = excluded.inherit_offset,
                url = excluded.url,
                username = excluded.username,
                password = '',
                password_enc = excluded.password_enc,
                uid_well = excluded.uid_well,
                name_well = excluded.name_well,
                uid_wellbore = excluded.uid_wellbore,
                name_wellbore = excluded.name_wellbore,
                uid_log = excluded.uid_log,
                name_log = excluded.name_log,
                uid_trajectory = excluded.uid_trajectory,
                name_trajectory = excluded.name_trajectory
        """, (
            profile_id, target_key, enabled, server_type, ssl_version, verify_tls,
            offset, inherit_offset, url, user, protected_password,
            uid_w, name_w, uid_wb, name_wb, uid_l, name_l, uid_traj, name_traj
        ))

    # =========================================================================
    # OPERACIONES CRUD: channel_mappings (con UPSERT At├│mico)
    # =========================================================================

    @staticmethod
    def _upsert_mapping(cursor: sqlite3.Cursor, mapping_data: dict) -> int:
        """UPSERT de un mapeo dentro de una transacción ya abierta."""
        cursor.execute("""
            INSERT INTO channel_mappings (
                connection_id, tab_name, raw_mnemonic, source_raw_mnemonic,
                witsml_channel, uom, description, offset, is_index,
                depth_index, time_index, enabled
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(connection_id, tab_name, raw_mnemonic) DO UPDATE SET
                source_raw_mnemonic = excluded.source_raw_mnemonic,
                witsml_channel = excluded.witsml_channel,
                uom = excluded.uom,
                description = excluded.description,
                offset = excluded.offset,
                is_index = excluded.is_index,
                depth_index = excluded.depth_index,
                time_index = excluded.time_index,
                enabled = excluded.enabled
        """, (
            mapping_data["connection_id"],
            mapping_data.get("tab_name", "General"),
            mapping_data["raw_mnemonic"],
            mapping_data.get("source_raw_mnemonic"),
            mapping_data["witsml_channel"],
            mapping_data.get("uom", "unitless"),
            mapping_data.get("description", ""),
            float(mapping_data.get("offset", 0.0) or 0.0),
            int(mapping_data.get("is_index", 0)),
            mapping_data.get("depth_index", "Not Present"),
            mapping_data.get("time_index", "Not Present"),
            int(mapping_data.get("enabled", 1))
        ))
        return cursor.lastrowid

    def save_mapping(self, mapping_data: dict) -> int:
        """Guarda o actualiza atómicamente un mapeo de canal con soporte para offset."""
        with self.get_db_connection() as conn:
            cursor = conn.cursor()
            row_id = self._upsert_mapping(cursor, mapping_data)
            conn.commit()
            return row_id

    def replace_mappings_for_tab(self, connection_id: int, tab_name: str, mappings: list) -> None:
        """
        Reemplaza todos los mapeos de una pestaña en una sola transacción.

        Si cualquier mapeo es inválido, se revierte el DELETE y se conservan los
        datos anteriores. Es la operación que usa MappingService al guardar.
        """
        with self.get_db_connection() as conn:
            cursor = conn.cursor()
            try:
                cursor.execute("BEGIN IMMEDIATE")
                cursor.execute(
                    "DELETE FROM channel_mappings WHERE connection_id = ? AND tab_name = ?",
                    (connection_id, tab_name),
                )
                for mapping_data in mappings:
                    self._upsert_mapping(cursor, mapping_data)
                conn.commit()
            except Exception:
                conn.rollback()
                raise

    def get_mappings(self, connection_id: int, tab_name: str = None) -> list:
        """Recupera los mapeos de canales incluyendo la columna offset."""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            if tab_name:
                cursor.execute("""
                    SELECT id, connection_id, tab_name, raw_mnemonic, source_raw_mnemonic,
                           witsml_channel, uom, description, offset, is_index,
                           depth_index, time_index, enabled
                    FROM channel_mappings
                    WHERE connection_id = ? AND tab_name = ?
                    ORDER BY id ASC
                """, (connection_id, tab_name))
            else:
                cursor.execute("""
                    SELECT id, connection_id, tab_name, raw_mnemonic, source_raw_mnemonic,
                           witsml_channel, uom, description, offset, is_index,
                           depth_index, time_index, enabled
                    FROM channel_mappings
                    WHERE connection_id = ?
                    ORDER BY id ASC
                """, (connection_id,))
            return [dict(row) for row in cursor.fetchall()]

    def delete_mapping(self, mapping_id: int):
        with self.get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM channel_mappings WHERE id = ?", (mapping_id,))
            conn.commit()

    def delete_mappings_by_tab(self, connection_id: int, tab_name: str):
        with self.get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                DELETE FROM channel_mappings 
                WHERE connection_id = ? AND tab_name = ?
            """, (connection_id, tab_name))
            conn.commit()

    # =========================================================================
    # OPERACIONES CRUD: telemetry_buffer (B├║fer de Salida)
    # =========================================================================

    def insert_buffer_batch(self, config_id: int, rows_batch: List[Tuple[float, list]]):
        if not rows_batch:
            return
        with self.get_db_connection() as conn:
            cursor = conn.cursor()
            query = """
                INSERT INTO telemetry_buffer (config_id, index_val, row_data_json, status)
                VALUES (?, ?, ?, 'Pending')
            """
            data_tuples = [
                (config_id, index_val, json.dumps(row_data))
                for index_val, row_data in rows_batch
            ]
            cursor.executemany(query, data_tuples)
            conn.commit()

    def get_pending_buffer(self, config_id: int, limit: int = 500) -> List[Tuple[int, list]]:
        with self.get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT id, row_data_json FROM telemetry_buffer
                WHERE config_id = ? AND status = 'Pending'
                ORDER BY id ASC LIMIT ?
            """, (config_id, limit))

            results = []
            for row in cursor.fetchall():
                try:
                    results.append((row['id'], json.loads(row['row_data_json'])))
                except Exception:
                    pass
            return results

    def get_pending_buffer_count(self, config_id: int) -> int:
        with self.get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT COUNT(*) FROM telemetry_buffer
                WHERE config_id = ? AND status = 'Pending'
            """, (config_id,))
            return cursor.fetchone()[0]

    def mark_buffer_sent(self, buffer_ids: List[int]):
        if not buffer_ids:
            return
        with self.get_db_connection() as conn:
            cursor = conn.cursor()
            placeholders = ",".join("?" for _ in buffer_ids)
            cursor.execute(f"DELETE FROM telemetry_buffer WHERE id IN ({placeholders})", buffer_ids)
            conn.commit()

    # =========================================================================
    # OPERACIONES CRUD: witsml_audit_log (Registro Circular Indexado)
    # =========================================================================

    def log_audit_event(self, conn_id: int, target: str, operation: str, code: int,
                        latency: float, summary: str, req_xml: str, resp_xml: str):
        """Registra un evento SOAP y poda autom├íticamente manteniendo los ├║ltimos 50."""
        now_utc = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.000Z')
        with self.get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO witsml_audit_log (
                    connection_id, target_server, timestamp_utc, operation, 
                    result_code, latency_ms, summary_msg, request_xml, response_xml
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (conn_id, target, now_utc, operation, code, latency, summary, req_xml, resp_xml))

            # Poda at├│mica indexada de alta velocidad
            cursor.execute("""
                DELETE FROM witsml_audit_log 
                WHERE target_server = ? AND connection_id = ? 
                AND id NOT IN (
                    SELECT id FROM witsml_audit_log 
                    WHERE target_server = ? AND connection_id = ? 
                    ORDER BY id DESC LIMIT 50
                )
            """, (target, conn_id, target, conn_id))
            conn.commit()

    def get_last_audit_events(self, conn_id: int, target: str) -> list:
        with self.get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT id, timestamp_utc, operation, result_code, latency_ms, summary_msg, request_xml, response_xml 
                FROM witsml_audit_log 
                WHERE connection_id = ? AND target_server = ? 
                ORDER BY id DESC LIMIT 50
            """, (conn_id, target))
            return [dict(row) for row in cursor.fetchall()]

    def get_audit_events_by_target(self, target: str, limit: int = 50) -> list:
        """Recupera la bitácora de un target sin exigir el id de conexión."""
        with self.get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT id, connection_id, target_server, timestamp_utc, operation,
                       result_code, latency_ms, summary_msg, request_xml, response_xml
                FROM witsml_audit_log
                WHERE target_server = ?
                ORDER BY id DESC LIMIT ?
            """, (target, int(limit)))
            return [dict(row) for row in cursor.fetchall()]

    def clear_audit_events(self, conn_id: int, target: str):
        with self.get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM witsml_audit_log WHERE connection_id = ? AND target_server = ?", (conn_id, target))
            conn.commit()

    def clear_audit_events_by_target(self, target: str):
        with self.get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM witsml_audit_log WHERE target_server = ?", (target,))
            conn.commit()

    # =========================================================================
    # OPERACIONES CRUD: connection_tabs
    # =========================================================================

    def get_connection_tabs(self, connection_id: int) -> list:
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS connection_tabs (
                    connection_id INTEGER NOT NULL,
                    tab_name TEXT NOT NULL,
                    tab_order INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (connection_id, tab_name)
                )
            """)
            cursor.execute(
                "SELECT tab_name FROM connection_tabs WHERE connection_id = ? ORDER BY tab_order ASC",
                (connection_id,)
            )
            rows = cursor.fetchall()
            if rows:
                return [r[0] for r in rows]
            
            # Si no hay pesta├▒as, registrar 'General' por defecto
            cursor.execute(
                "INSERT OR IGNORE INTO connection_tabs (connection_id, tab_name, tab_order) VALUES (?, 'General', 0)",
                (connection_id,)
            )
            conn.commit()
            return ["General"]
            
    def save_connection_tabs(self, connection_id: int, tab_names: list):
        """Persiste la lista ordenada de pesta├▒as preservando su tab_order."""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM connection_tabs WHERE connection_id = ?", (connection_id,))
            for order_idx, name in enumerate(tab_names):
                cursor.execute(
                    "INSERT INTO connection_tabs (connection_id, tab_name, tab_order) VALUES (?, ?, ?)",
                    (connection_id, str(name).strip(), order_idx)
                )
            conn.commit()

    def rename_connection_tab(self, connection_id: int, old_name: str, new_name: str) -> bool:
        """Actualiza transaccionalmente el nombre de la pesta├▒a en cat├ílogo y en los canales."""
        old_clean = str(old_name).strip()
        new_clean = str(new_name).strip()
        if not old_clean or not new_clean or old_clean == new_clean:
            return False

        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            # 1. Actualizar cat├ílogo de pesta├▒as
            cursor.execute(
                "UPDATE connection_tabs SET tab_name = ? WHERE connection_id = ? AND tab_name = ?",
                (new_clean, connection_id, old_clean)
            )
            # 2. Actualizar registros de mapeo de canales
            cursor.execute(
                "UPDATE channel_mappings SET tab_name = ? WHERE connection_id = ? AND tab_name = ?",
                (new_clean, connection_id, old_clean)
            )
            conn.commit()
            return True
            
    def delete_connection_tab(self, conn_id: int, tab_name: str):
        with self.get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM connection_tabs WHERE connection_id = ? AND tab_name = ?", (conn_id, tab_name))
            cursor.execute("DELETE FROM channel_mappings WHERE connection_id = ? AND tab_name = ?", (conn_id, tab_name))
            conn.commit()
