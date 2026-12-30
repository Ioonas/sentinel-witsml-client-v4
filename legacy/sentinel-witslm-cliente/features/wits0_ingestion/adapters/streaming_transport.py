"""
features/wits0_ingestion/adapters/streaming_transport.py
Adaptador de transporte de bajo nivel para flujos de telemetría WITS0.

Soporta TCP cliente, TCP servidor, UDP y Serial RS-232/USB con pyserial.
Mantiene la API nueva basada en IngestionListenerPort y conserva los métodos
de la API anterior para no romper integraciones existentes.
"""
from __future__ import annotations

import socket
import threading
import time
from typing import Callable, Dict, Optional, Tuple

from features.wits0_ingestion.domain.models import ConnectionConfig, TransportType
from features.wits0_ingestion.ports.transport_port import Wits0TransportPort

try:
    import serial
except ImportError:  # pragma: no cover - depende del entorno de despliegue
    serial = None


class StreamingTransportAdapter(Wits0TransportPort):
    """Adaptador multihilo para ingesta continua de tramas WITS0."""

    def __init__(self):
        self._threads: Dict[int, threading.Thread] = {}
        self._running_flags: Dict[int, bool] = {}
        self._sockets: Dict[int, socket.socket] = {}
        self._client_sockets: Dict[int, socket.socket] = {}
        self._frame_buffers: Dict[int, str] = {}

    # -------------------------------------------------------------------------
    # API vigente (IngestionListenerPort)
    # -------------------------------------------------------------------------
    def start_connection(self, config: ConnectionConfig, listener) -> bool:
        """Abre el enlace y publica tramas completas y estados en el listener."""
        def on_chunk(conn_id: int, data: bytes) -> None:
            self._emit_frames(conn_id, data, listener)

        def on_status(conn_id: int, text: str, color: str) -> None:
            listener.on_status_changed(conn_id, text, color)

        return self._spawn_worker(config, on_chunk, on_status)

    def stop_connection(self, conn_id: int) -> bool:
        """Detiene el enlace. Devuelve True si estaba marcado como activo."""
        was_running = bool(self._running_flags.get(conn_id, False))
        self.stop_listening(conn_id)
        return was_running

    def is_running(self, conn_id: int) -> bool:
        return bool(self._running_flags.get(conn_id, False))

    # -------------------------------------------------------------------------
    # API anterior conservada para compatibilidad
    # -------------------------------------------------------------------------
    def is_connected(self, conn_id: int) -> bool:
        return self.is_running(conn_id)

    def start_listening(
        self,
        config: ConnectionConfig,
        on_data_chunk_received: Callable[[int, bytes], None],
        on_error_or_status: Callable[[int, str, str], None],
    ) -> bool:
        return self._spawn_worker(config, on_data_chunk_received, on_error_or_status)

    def stop_listening(self, conn_id: int) -> None:
        self._running_flags[conn_id] = False

        for collection in (self._sockets, self._client_sockets):
            sock = collection.pop(conn_id, None)
            if sock:
                try:
                    sock.close()
                except Exception:
                    pass

        thread = self._threads.pop(conn_id, None)
        if thread and thread.is_alive():
            thread.join(timeout=0.5)
        self._frame_buffers.pop(conn_id, None)

    # -------------------------------------------------------------------------
    # Prueba real del recurso físico, sin iniciar la escucha continua
    # -------------------------------------------------------------------------
    def test_connection(self, config: ConnectionConfig) -> Tuple[bool, str]:
        if config.transport_type == TransportType.SERIAL:
            return self._test_serial(config)
        if config.transport_type == TransportType.TCP_SERVER:
            return self._test_tcp_server(config)
        if config.transport_type == TransportType.UDP:
            return self._test_udp(config)
        return self._test_tcp_client(config)

    def _test_serial(self, config: ConnectionConfig) -> Tuple[bool, str]:
        if serial is None:
            return False, "pyserial no está instalado; no se puede probar el puerto serie."
        ser = None
        try:
            ser = serial.Serial(**self._serial_settings(config))
            return True, (
                f"Puerto {config.serial_port} disponible a {config.baudrate} bps "
                f"({config.bytesize}{config.parity}{config.stopbits})."
            )
        except Exception as exc:
            return False, f"No se pudo abrir {config.serial_port}: {exc}"
        finally:
            if ser is not None:
                try:
                    ser.close()
                except Exception:
                    pass

    def _test_tcp_client(self, config: ConnectionConfig) -> Tuple[bool, str]:
        sock = None
        try:
            sock = socket.create_connection((config.host, config.port), timeout=2.0)
            return True, f"TCP {config.host}:{config.port} accesible."
        except OSError as exc:
            return False, f"No se pudo conectar a {config.host}:{config.port}: {exc}"
        finally:
            if sock is not None:
                try:
                    sock.close()
                except Exception:
                    pass

    def _test_tcp_server(self, config: ConnectionConfig) -> Tuple[bool, str]:
        sock = None
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((config.bind_host, config.port))
            sock.listen(1)
            return True, f"TCP servidor disponible en {config.bind_host}:{config.port}."
        except OSError as exc:
            return False, f"No se pudo abrir {config.bind_host}:{config.port}: {exc}"
        finally:
            if sock is not None:
                try:
                    sock.close()
                except Exception:
                    pass

    def _test_udp(self, config: ConnectionConfig) -> Tuple[bool, str]:
        sock = None
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.bind((config.bind_host, config.port))
            return True, f"UDP disponible en {config.bind_host}:{config.port}."
        except OSError as exc:
            return False, f"No se pudo abrir UDP {config.bind_host}:{config.port}: {exc}"
        finally:
            if sock is not None:
                try:
                    sock.close()
                except Exception:
                    pass

    # -------------------------------------------------------------------------
    # Arranque de workers
    # -------------------------------------------------------------------------
    def _spawn_worker(
        self,
        config: ConnectionConfig,
        on_chunk: Callable[[int, bytes], None],
        on_status: Callable[[int, str, str], None],
    ) -> bool:
        conn_id = config.id
        if conn_id is None:
            return False

        self.stop_listening(conn_id)
        self._running_flags[conn_id] = True
        self._frame_buffers[conn_id] = ""

        if config.transport_type == TransportType.SERIAL:
            target = self._run_serial_listener
        elif config.transport_type == TransportType.TCP_SERVER:
            target = self._run_tcp_server
        elif config.transport_type == TransportType.UDP:
            target = self._run_udp_listener
        else:
            target = self._run_tcp_client

        thread = threading.Thread(
            target=target,
            args=(config, on_chunk, on_status),
            daemon=True,
        )
        self._threads[conn_id] = thread
        thread.start()
        return True

    # -------------------------------------------------------------------------
    # Serial
    # -------------------------------------------------------------------------
    def _serial_settings(self, config: ConnectionConfig) -> Dict[str, object]:
        if serial is None:
            raise RuntimeError("pyserial no está instalado")

        parity_map = {
            "N": getattr(serial, "PARITY_NONE", "N"),
            "E": getattr(serial, "PARITY_EVEN", "E"),
            "O": getattr(serial, "PARITY_ODD", "O"),
            "M": getattr(serial, "PARITY_MARK", "M"),
            "S": getattr(serial, "PARITY_SPACE", "S"),
        }
        bytesize_map = {
            5: getattr(serial, "FIVEBITS", 5),
            6: getattr(serial, "SIXBITS", 6),
            7: getattr(serial, "SEVENBITS", 7),
            8: getattr(serial, "EIGHTBITS", 8),
        }
        stopbits_map = {
            1: getattr(serial, "STOPBITS_ONE", 1),
            2: getattr(serial, "STOPBITS_TWO", 2),
        }
        parity = str(config.parity or "N").upper()[:1]
        return {
            "port": config.serial_port,
            "baudrate": int(config.baudrate or 9600),
            "parity": parity_map.get(parity, parity_map["N"]),
            "bytesize": bytesize_map.get(int(config.bytesize or 8), bytesize_map[8]),
            "stopbits": stopbits_map.get(int(config.stopbits or 1), stopbits_map[1]),
            "timeout": 0.2,
        }

    def _run_serial_listener(self, config, on_chunk, on_status):
        conn_id = config.id
        ser = None
        try:
            ser = serial.Serial(**self._serial_settings(config))
            on_status(
                conn_id,
                f"Conectado a {config.serial_port} @ {config.baudrate} bps",
                "#216747",
            )

            while self._running_flags.get(conn_id, False):
                waiting = ser.in_waiting
                to_read = waiting if waiting > 0 else 1
                chunk = ser.read(to_read)
                if chunk:
                    on_chunk(conn_id, chunk)
                else:
                    time.sleep(0.01)
        except Exception as exc:
            if self._running_flags.get(conn_id, False):
                on_status(conn_id, f"Fallo Serial: {exc}", "#A52F32")
        finally:
            self._running_flags[conn_id] = False
            if ser is not None:
                try:
                    ser.close()
                except Exception:
                    pass
            on_status(conn_id, "Detenido", "#5A6B7A")

    # -------------------------------------------------------------------------
    # TCP cliente
    # -------------------------------------------------------------------------
    def _run_tcp_client(self, config, on_chunk, on_status):
        conn_id = config.id
        while self._running_flags.get(conn_id, False):
            sock = None
            try:
                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                sock.settimeout(2.0)
                self._sockets[conn_id] = sock
                sock.connect((config.host, config.port))
                sock.settimeout(1.0)
                on_status(conn_id, f"Conectado a {config.host}:{config.port}", "#216747")

                while self._running_flags.get(conn_id, False):
                    try:
                        data = sock.recv(4096)
                        if not data:
                            break
                        on_chunk(conn_id, data)
                    except socket.timeout:
                        continue
            except Exception:
                if not self._running_flags.get(conn_id, False):
                    break
                on_status(conn_id, "Reintentando...", "#80520D")
            finally:
                if sock:
                    try:
                        sock.close()
                    except Exception:
                        pass
                    if self._sockets.get(conn_id) is sock:
                        self._sockets.pop(conn_id, None)
                if not self._running_flags.get(conn_id, False):
                    break
                time.sleep(2.0)

    # -------------------------------------------------------------------------
    # TCP servidor
    # -------------------------------------------------------------------------
    def _run_tcp_server(self, config, on_chunk, on_status):
        conn_id = config.id
        server = None
        try:
            server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            server.bind((config.bind_host, config.port))
            server.listen(5)
            server.settimeout(1.0)
            self._sockets[conn_id] = server
            on_status(
                conn_id,
                f"Escuchando en {config.bind_host}:{config.port}",
                "#216747",
            )

            while self._running_flags.get(conn_id, False):
                try:
                    client, address = server.accept()
                except socket.timeout:
                    continue

                self._client_sockets[conn_id] = client
                client.settimeout(1.0)
                on_status(conn_id, f"Conectado a {address[0]}:{address[1]}", "#216747")
                try:
                    while self._running_flags.get(conn_id, False):
                        try:
                            data = client.recv(4096)
                            if not data:
                                break
                            on_chunk(conn_id, data)
                        except socket.timeout:
                            continue
                finally:
                    try:
                        client.close()
                    except Exception:
                        pass
                    if self._client_sockets.get(conn_id) is client:
                        self._client_sockets.pop(conn_id, None)
                    if self._running_flags.get(conn_id, False):
                        on_status(
                            conn_id,
                            f"Escuchando en {config.bind_host}:{config.port}",
                            "#216747",
                        )
        except Exception as exc:
            if self._running_flags.get(conn_id, False):
                on_status(conn_id, f"Error TCP servidor: {exc}", "#A52F32")
        finally:
            self._running_flags[conn_id] = False
            if server is not None:
                try:
                    server.close()
                except Exception:
                    pass
                if self._sockets.get(conn_id) is server:
                    self._sockets.pop(conn_id, None)
            on_status(conn_id, "Detenido", "#5A6B7A")

    # -------------------------------------------------------------------------
    # UDP
    # -------------------------------------------------------------------------
    def _run_udp_listener(self, config, on_chunk, on_status):
        conn_id = config.id
        sock = None
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.settimeout(1.0)
            sock.bind((config.bind_host, config.port))
            self._sockets[conn_id] = sock
            on_status(
                conn_id,
                f"Escuchando en {config.bind_host}:{config.port} (UDP)",
                "#216747",
            )

            while self._running_flags.get(conn_id, False):
                try:
                    data, _ = sock.recvfrom(4096)
                    if data:
                        on_chunk(conn_id, data)
                except socket.timeout:
                    continue
        except Exception as exc:
            if self._running_flags.get(conn_id, False):
                on_status(conn_id, f"Error UDP: {exc}", "#A52F32")
        finally:
            self._running_flags[conn_id] = False
            if sock is not None:
                try:
                    sock.close()
                except Exception:
                    pass
                if self._sockets.get(conn_id) is sock:
                    self._sockets.pop(conn_id, None)
            on_status(conn_id, "Detenido", "#5A6B7A")

    # -------------------------------------------------------------------------
    # Ensamblado de tramas WITS0 (&& ... !!)
    # -------------------------------------------------------------------------
    def _emit_frames(self, conn_id: int, data: bytes, listener) -> None:
        if isinstance(data, str):
            text = data
        else:
            text = bytes(data).decode("latin-1", errors="replace")

        buffer = self._frame_buffers.get(conn_id, "") + text
        frames = []
        while True:
            start = buffer.find("&&")
            if start < 0:
                # Conserva un '&' final por si el delimitador llegó partido.
                buffer = buffer[-1:] if buffer.endswith("&") else ""
                break
            if start > 0:
                buffer = buffer[start:]

            end = buffer.find("!!", 2)
            if end < 0:
                break
            frames.append(buffer[: end + 2])
            buffer = buffer[end + 2:]

        # Evita crecimiento sin límite si el emisor nunca cierra una trama.
        self._frame_buffers[conn_id] = buffer[-8192:]
        for frame in frames:
            listener.on_raw_frame_received(conn_id, frame)
