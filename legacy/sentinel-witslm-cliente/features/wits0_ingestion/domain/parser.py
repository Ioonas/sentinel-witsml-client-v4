"""
features/wits0_ingestion/domain/parser.py
Parser puro de tramas WITS0 (&&...!!).
"""
from typing import Dict


class Wits0Parser:
    """Parser estático para tramas WITS0 delimitadas por && y !!."""

    @classmethod
    def parse_packet(cls, raw_frame: str) -> Dict[str, str]:
        """
        Decodifica una trama WITS0 delimitada o no delimitada.
        Retorna un diccionario {codigo_4_digitos: valor_string}.
        """
        data = {}
        if not raw_frame:
            return data

        # Limpiar delimitadores && y !!
        clean_text = raw_frame.replace("&&", "").replace("!!", "").strip()
        lines = clean_text.splitlines()

        for line in lines:
            line_str = line.strip()
            # Ignorar líneas menores a 4 caracteres (requiere al menos el código de 4 dígitos)
            if len(line_str) < 4:
                continue

            code = line_str[:4].replace(".", "").zfill(4)
            val = line_str[4:].strip()
            data[code] = val

        return data

    @classmethod
    def parse_frame(cls, raw_frame: str) -> Dict[str, str]:
        """Alias de compatibilidad para parse_packet."""
        return cls.parse_packet(raw_frame)

    @classmethod
    def parse(cls, raw_frame: str) -> Dict[str, str]:
        """Alias de compatibilidad para parse_packet."""
        return cls.parse_packet(raw_frame)