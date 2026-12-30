from collections import deque
from typing import Dict, List, Optional, Any


class LiveChannelBuffer:
    """Mantiene un búfer circular de los últimos N valores numéricos recibidos por canal."""
    def __init__(self, max_history: int = 30):
        self.max_history = max_history
        self._history: Dict[str, deque] = {}
        self._current_values: Dict[str, str] = {}

    def push_data(self, data_dict: Dict[str, Any]) -> List[str]:
        """Procesa una trama entrante y retorna los códigos normalizados que fueron actualizados."""
        updated_codes = []
        for raw_k, raw_v in data_dict.items():
            code = str(raw_k).replace(".", "").strip().zfill(4)
            self._current_values[code] = str(raw_v)
            try:
                val_float = float(raw_v)
                if code not in self._history:
                    self._history[code] = deque(maxlen=self.max_history)
                self._history[code].append(val_float)
            except (ValueError, TypeError):
                pass
            updated_codes.append(code)
        return updated_codes

    def has_channel(self, channel_code: str) -> bool:
        """Indica si el canal ha recibido alguna trama de telemetría activa."""
        clean = str(channel_code).replace(".", "").strip().zfill(4)
        return clean in self._current_values

    def get_history(self, channel_code: str) -> List[float]:
        clean = str(channel_code).replace(".", "").strip().zfill(4)
        return list(self._history.get(clean, []))

    def get_current_value(self, channel_code: str) -> Optional[str]:
        clean = str(channel_code).replace(".", "").strip().zfill(4)
        return self._current_values.get(clean)

    def get_all_active_signals(self) -> Dict[str, Any]:
        """Retorna un diccionario de {codigo: ultimo_valor} para todos los canales con datos en vivo."""
        res = {}
        for code, raw_str in self._current_values.items():
            hist = self._history.get(code)
            if hist:
                res[code] = hist[-1]
            else:
                try:
                    res[code] = float(raw_str)
                except (ValueError, TypeError):
                    res[code] = raw_str
        return res

    @property
    def buffer(self) -> Dict[str, deque]:
        """Propiedad de compatibilidad que expone el historial por canal."""
        return self._history

    def clear(self) -> None:
        self._history.clear()
        self._current_values.clear()