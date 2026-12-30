"""
features/witsml_transmission/adapters/qt_transmission_workers.py
Trabajadores en hilos desacoplados (QThread) para transmisión SOAP continua
y consultas asíncronas de servidores WITSML conforme a Energistics v1.4.1 / v1.3.1.
"""
import threading
import time
from typing import List, Dict, Any, Optional, Callable

from PySide6.QtCore import QThread, Signal

from features.witsml_transmission.domain.models import (
    ServerTargetConfig, LogDataBatch, LogCurveDefinition, CurveDefinition, TransmissionResult
)
from features.witsml_transmission.domain.soap_builder import format_witsml_datetime, sanitize_wits_value
from features.channel_mapping.domain.catalogs import DEFAULT_WITS0_CATALOG
from shared.domain.uom import convert_value, NULL_WITS_VALUE
from shared.licensing.domain.models import LicenseAccessDeniedError, SystemModule


class WitsmlRequestWorker(QThread):
    """
    Worker asíncrono para ejecutar peticiones SOAP puntuales (GetVersion, GetCap,
    fetch_wells, fetch_wellbores, etc.) en segundo plano sin congelar la GUI.
    """
    finished_signal = Signal(bool, object)  # (success: bool, result: object)

    def __init__(self, target_function: Callable, *args, parent=None, **kwargs):
        super().__init__(parent)
        self.target_function = target_function
        self.args = args
        self.kwargs = kwargs

    def run(self):
        try:
            result = self.target_function(*self.args, **self.kwargs)
            if isinstance(result, tuple) and len(result) >= 2:
                # Si retorna (ok, msg, data) o (ok, data)
                ok = bool(result[0])
                data = result[1] if len(result) == 2 else result[2]
                self.finished_signal.emit(ok, data)
            else:
                self.finished_signal.emit(True, result)
        except Exception as e:
            self.finished_signal.emit(False, str(e))


def _normalize_code(raw_code: Any) -> str:
    """Normaliza un código WITS0 a cuatro dígitos (108 / 1.08 -> 0108)."""
    if raw_code is None:
        return ""
    digits = "".join(ch for ch in str(raw_code).replace(".", "").strip() if ch.isdigit())
    return digits.zfill(4) if digits else ""


def _channel_field(channel: Any, name: str, default: Any = None) -> Any:
    """Lee un campo de un mapeo representado como dict o como dataclass."""
    if isinstance(channel, dict):
        return channel.get(name, default)
    return getattr(channel, name, default)


def channel_index_role(channel: Any) -> Optional[str]:
    """
    Devuelve el rol de índice de un canal: 'time', 'depth' o None.
    Si un mapeo declara ambos roles, el tiempo tiene precedencia.
    """
    depth_role = _channel_field(channel, "depth_index", "")
    time_role = _channel_field(channel, "time_index", "")
    if time_role in ("Date Time", "Present"):
        return "time"
    if depth_role == "Present" or bool(_channel_field(channel, "is_index", False)):
        return "depth"
    return None


def order_channels_with_index_first(channels: List[Any]) -> List[Any]:
    """
    Coloca un único índice maestro al inicio. Se prioriza el índice de tiempo;
    si no existe, el de profundidad; y por compatibilidad, el flag `is_index`.
    """
    time_channels: List[Any] = []
    depth_channels: List[Any] = []
    regular_channels: List[Any] = []

    for channel in channels:
        role = channel_index_role(channel)
        if role == "time":
            time_channels.append(channel)
        elif role == "depth":
            depth_channels.append(channel)
        else:
            regular_channels.append(channel)

    primary_pool = time_channels or depth_channels
    if not primary_pool:
        return list(channels)

    primary = primary_pool[0]
    ordered = [primary]
    ordered.extend(ch for ch in channels if ch is not primary)
    return ordered


class MultiWitsmlSenderWorker(QThread):
    """
    Worker continuo que despacha periódicamente lotes SOAP WMLS_UpdateInStore
    hacia todos los servidores habilitados sin bloquear la UI.

    Cuando recibe un ``TransmissionService`` delega el despacho en
    ``dispatch_batch`` para conservar la auditoría, el aislamiento de fallos
    por destino y la aplicación del offset de servidor.
    """
    packet_sent_signal = Signal(str, int, float, bool)  # (server_key, status_code, latency_ms, success)
    # (server_key, ok_total, error_total, rows, latency_ms, buffered, last_ts, index)
    metrics_signal = Signal(str, int, int, int, float, int, str, str)
    error_signal = Signal(str, str)                     # (server_key, error_message)

    def __init__(
        self,
        transport=None,
        targets: Optional[List[ServerTargetConfig]] = None,
        selected_channels: Optional[List[Any]] = None,
        telemetry_buffer=None,
        cadence_seconds: float = 1.0,
        parent=None,
        transmission_service=None,
        connection_id: int = 0,
        license_service=None,
    ):
        super().__init__(parent)
        self.transport = transport
        self.transmission_service = transmission_service
        self.targets = targets or []
        self.selected_channels = selected_channels or []
        self.telemetry_buffer = telemetry_buffer
        self.connection_id = int(connection_id or 0)
        self.cadence = max(0.5, float(cadence_seconds))
        self.license_service = (
            license_service
            or getattr(transmission_service, "license_service", None)
        )
        self._running = True

        # Estado volátil compartido entre el hilo de ingesta y el de transmisión.
        self._latest_values: Dict[str, Any] = {}
        self._values_lock = threading.Lock()
        self._data_version = 0
        self._target_stats: Dict[str, List[int]] = {}

    # -------------------------------------------------------------------------
    # API pública
    # -------------------------------------------------------------------------
    def stop(self):
        self._running = False

    def enqueue_telemetry(self, data: Dict[str, Any]) -> None:
        """Actualiza el snapshot de últimos valores recibidos desde WITS0."""
        if not data:
            return
        with self._values_lock:
            for raw_key, value in data.items():
                if value is None:
                    continue
                key = _normalize_code(raw_key)
                self._latest_values[str(raw_key)] = value
                if key:
                    self._latest_values[key] = value
                    if len(key) == 4:
                        self._latest_values[f"{key[:2]}.{key[2:]}"] = value
            # Cada trama nueva habilita un despacho, aunque los valores sean
            # iguales (p. ej. logs de tiempo con distinto timestamp).
            self._data_version += 1

    def get_all_latest_values(self) -> Dict[str, Any]:
        """Retorna una copia segura del último snapshot de telemetría."""
        with self._values_lock:
            snapshot = dict(self._latest_values)

        # Compatibilidad con buffers externos que ya expongan el método.
        buffer_obj = self.telemetry_buffer
        if buffer_obj is not None and hasattr(buffer_obj, "get_all_latest_values"):
            try:
                external = buffer_obj.get_all_latest_values() or {}
                if isinstance(external, dict):
                    snapshot.update(external)
            except Exception:
                pass
        return snapshot

    # -------------------------------------------------------------------------
    # Ciclo de despacho
    # -------------------------------------------------------------------------
    def _license_module_active(self, module: SystemModule) -> bool:
        if self.license_service is None:
            return True
        return self.license_service.is_module_active(module.value)

    @staticmethod
    def _target_is_optional(target: Any) -> bool:
        key = str(getattr(target, "key", "primary") or "primary").strip().lower()
        return key in {"secondary", "internal"}

    def _validate_license_for_run(self) -> Optional[str]:
        """Valida los módulos premium necesarios antes de iniciar el ciclo SOAP."""
        if self.license_service is None:
            return None

        needs_multi_server = (
            len(self.targets) > 1
            or any(self._target_is_optional(target) for target in self.targets)
        )
        if needs_multi_server and not self._license_module_active(SystemModule.MULTI_SERVER):
            return (
                "El uso de servidores secundario/interno o la transmisión "
                "paralela requiere el módulo 'multi_server' activo en la licencia."
            )

        for channel in self.selected_channels:
            raw_code = _normalize_code(self._field(channel, "raw_mnemonic", ""))
            src_code = _normalize_code(self._field(channel, "source_raw_mnemonic", ""))
            if src_code and src_code != "0000" and src_code != raw_code:
                if not self._license_module_active(SystemModule.ADVANCED_ROUTING):
                    return (
                        "El re-enrutamiento físico de canales requiere el módulo "
                        "'advanced_routing' activo en la licencia."
                    )

            eff_code = src_code if (src_code and src_code != "0000" and src_code != raw_code) else raw_code
            target_uom = str(self._field(channel, "uom", "unitless") or "unitless").strip()
            cat_entry = DEFAULT_WITS0_CATALOG.get(eff_code, ("", "unitless"))
            native_uom = cat_entry[1] if isinstance(cat_entry, tuple) else "unitless"
            if target_uom and target_uom != native_uom and target_uom != "unitless":
                if not self._license_module_active(SystemModule.UOM_CONVERSION):
                    return (
                        "La conversión dimensional de unidades requiere el módulo "
                        "'uom_conversion' activo en la licencia."
                    )
        return None

    def run(self):
        ordered_channels = self._order_channels_with_index_first()
        if not ordered_channels:
            return

        license_error = self._validate_license_for_run()
        if license_error:
            for target in self.targets:
                self._register_failure(target, license_error)
            return

        curve_defs: List[LogCurveDefinition] = []
        is_time_batch = False

        for pos, ch in enumerate(ordered_channels):
            w_mnem = str(self._field(ch, "witsml_channel", "") or "CURVE")
            uom = str(self._field(ch, "uom", "unitless") or "unitless")
            desc = str(self._field(ch, "description", "") or "")

            # Solo la primera curva es el índice maestro del log. Un canal con
            # rol de tiempo que no sea primario no debe convertir el lote entero
            # en un log de tiempo.
            is_primary_index = (pos == 0)
            if is_primary_index:
                is_time_batch = channel_index_role(ch) == "time"

            curve_defs.append(LogCurveDefinition(
                mnemonic=w_mnem,
                uom=uom,
                description=desc,
                is_index=is_primary_index,
            ))

        last_sent_version = -1
        while self._running:
            t_loop_start = time.perf_counter()
            telemetry_snapshot = self.get_all_latest_values()

            # Sin datos nuevos no se genera tráfico basura hacia el servidor.
            if not telemetry_snapshot:
                self._sleep_remaining(t_loop_start)
                continue

            with self._values_lock:
                current_version = self._data_version
            if current_version == last_sent_version and self.telemetry_buffer is None:
                self._sleep_remaining(t_loop_start)
                continue

            timestamp_str = format_witsml_datetime()
            values: List[str] = []
            index_value: Optional[str] = None

            for pos, ch in enumerate(ordered_channels):
                raw_code = _normalize_code(self._field(ch, "raw_mnemonic", ""))
                src_code = _normalize_code(self._field(ch, "source_raw_mnemonic", ""))
                eff_code = src_code if (src_code and src_code != "0000" and src_code != raw_code) else raw_code

                target_uom = str(self._field(ch, "uom", "unitless") or "unitless").strip()
                cat_entry = DEFAULT_WITS0_CATALOG.get(eff_code, ("", "unitless"))
                native_uom = cat_entry[1] if isinstance(cat_entry, tuple) else "unitless"
                ch_offset = float(self._field(ch, "offset", 0.0) or 0.0)

                raw_val = self._lookup_value(telemetry_snapshot, eff_code)
                is_index = (pos == 0)

                # Índice de tiempo: se usa el valor mapeado si es válido; en su
                # defecto se usa la marca temporal de recepción.
                if is_index and is_time_batch:
                    if raw_val is None or str(raw_val).strip() in ("", "-999.25"):
                        final_str = timestamp_str
                    else:
                        final_str = str(raw_val).strip()
                    values.append(final_str)
                    index_value = final_str
                    continue

                if raw_val is None:
                    final_str = "-999.25"
                else:
                    try:
                        f_val = float(raw_val)
                    except (ValueError, TypeError):
                        final_str = str(raw_val)
                    else:
                        if abs(f_val - NULL_WITS_VALUE) < 1e-4:
                            final_str = "-999.25"
                        else:
                            adj_val = f_val + ch_offset
                            if target_uom != native_uom and target_uom != "unitless":
                                c_val = convert_value(adj_val, native_uom, target_uom)
                                # No se transmite un valor sin convertir.
                                final_str = "-999.25" if c_val is None else f"{c_val:.4f}"
                            else:
                                final_str = f"{adj_val:.4f}"

                values.append(final_str)
                if is_index:
                    index_value = final_str

            # El índice de profundidad debe ser numérico; si no hay dato se
            # espera al siguiente ciclo en lugar de enviar una fila inválida.
            if not is_time_batch:
                if index_value in (None, "", "-999.25"):
                    self._sleep_remaining(t_loop_start)
                    continue
                try:
                    float(index_value)
                except (ValueError, TypeError):
                    self._sleep_remaining(t_loop_start)
                    continue

            rest_values = values[1:]
            raw_row = (index_value, rest_values)

            if self.transmission_service is not None:
                self._dispatch_via_service(curve_defs, raw_row, is_time_batch, timestamp_str, len(telemetry_snapshot))
            else:
                self._dispatch_direct(curve_defs, raw_row, is_time_batch, timestamp_str, len(telemetry_snapshot))

            last_sent_version = current_version
            self._sleep_remaining(t_loop_start)

    # -------------------------------------------------------------------------
    # Estrategias de despacho
    # -------------------------------------------------------------------------
    def _dispatch_via_service(
        self,
        curve_defs: List[LogCurveDefinition],
        raw_row: tuple,
        is_time_batch: bool,
        timestamp_str: str,
        buffered: int,
    ):
        try:
            results = self.transmission_service.dispatch_batch(
                self.targets,
                curve_defs,
                [raw_row],
                connection_id=self.connection_id,
                is_time_index=is_time_batch,
            )
        except LicenseAccessDeniedError as e:
            for target in self.targets:
                self._register_failure(target, str(e))
            self._running = False
            return
        except Exception as e:
            for target in self.targets:
                self._register_failure(target, str(e))
            return

        for target in self.targets:
            res = results.get(target.key)
            if res is None:
                continue
            self._register_result(target, res, curve_defs, timestamp_str, buffered, raw_row[0])

    def _dispatch_direct(
        self,
        curve_defs: List[LogCurveDefinition],
        raw_row: tuple,
        is_time_batch: bool,
        timestamp_str: str,
        buffered: int,
    ):
        index_val, rest = raw_row
        for target in self.targets:
            if not self._running:
                break
            if not getattr(target, "enabled", True) or not getattr(target, "url", ""):
                continue

            if is_time_batch:
                eff_index = str(index_val)
            else:
                try:
                    eff_index = f"{float(index_val) + float(target.offset or 0.0):.2f}"
                except (ValueError, TypeError):
                    eff_index = str(index_val)

            clean_rest = [sanitize_wits_value(v) for v in rest]
            batch = LogDataBatch(
                curve_definitions=curve_defs,
                rows=[[eff_index] + clean_rest],
                start_index_str=eff_index,
                end_index_str=eff_index,
                is_time_index=is_time_batch,
            )
            try:
                res = self.transport.send_batch(target, batch)
            except Exception as e:
                self._register_failure(target, str(e))
                continue
            self._register_result(target, res, curve_defs, timestamp_str, buffered, eff_index)

    def _register_result(
        self,
        target: ServerTargetConfig,
        res: TransmissionResult,
        curve_defs: List[LogCurveDefinition],
        timestamp_str: str,
        buffered: int,
        index_val: Any,
    ):
        stats = self._target_stats.setdefault(target.key, [0, 0])
        if res.success:
            stats[0] += 1
        else:
            stats[1] += 1
            self.error_signal.emit(target.key, res.summary_message)

        self.packet_sent_signal.emit(target.key, res.status_code, res.latency_ms, res.success)
        self.metrics_signal.emit(
            target.key,
            stats[0],
            stats[1],
            len(curve_defs),
            res.latency_ms,
            buffered,
            timestamp_str,
            str(index_val),
        )

    def _register_failure(self, target: ServerTargetConfig, message: str):
        stats = self._target_stats.setdefault(target.key, [0, 0])
        stats[1] += 1
        self.error_signal.emit(target.key, message)
        self.packet_sent_signal.emit(target.key, -1, 0.0, False)
        self.metrics_signal.emit(target.key, stats[0], stats[1], 0, 0.0, 0, "", "")

    # -------------------------------------------------------------------------
    # Utilidades internas
    # -------------------------------------------------------------------------
    def _sleep_remaining(self, loop_start: float):
        elapsed = time.perf_counter() - loop_start
        time.sleep(max(0.05, self.cadence - elapsed))

    def _order_channels_with_index_first(self) -> List[Any]:
        """Coloca un único índice maestro al inicio, conservando el resto del orden."""
        return order_channels_with_index_first(self.selected_channels)

    @staticmethod
    def _field(ch: Any, name: str, default: Any = None) -> Any:
        return _channel_field(ch, name, default)

    @staticmethod
    def _lookup_value(snapshot: Dict[str, Any], code: str) -> Any:
        if not code:
            return None
        candidates = [
            code,
            f"{code[:2]}.{code[2:]}" if len(code) == 4 else code,
            code.zfill(4),
        ]
        for key in candidates:
            if key in snapshot:
                return snapshot[key]
        return None
