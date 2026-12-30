from typing import Protocol, Dict


class IngestionListenerPort(Protocol):
    """Puerto de salida (Callback / Observador) para eventos de ingesta WITS0."""

    def on_raw_frame_received(self, conn_id: int, raw_frame: str) -> None:
        """Notifica la captura íntegra de una trama delimitada por && y !!."""
        ...

    def on_data_parsed(self, conn_id: int, data: Dict[str, str]) -> None:
        """Notifica el diccionario de valores WITS decodificados {'0108': '1250.2', ...}."""
        ...

    def on_status_changed(self, conn_id: int, status_text: str, color_hex: str) -> None:
        """Notifica un cambio de estado del enlace (conectado, desconectado, reintento)."""
        ...

    def on_log_emitted(self, conn_id: int, level: str, message: str) -> None:
        """Notifica eventos de registro o diagnóstico técnico."""
        ...