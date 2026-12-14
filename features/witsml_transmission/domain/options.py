"""Construcción y validación de OptionsIn (Store API 1.4.1 §6.1.7 y §6.6.2.1)."""
import re
from typing import Dict, Mapping

from features.witsml_transmission.domain.models import Function

_TOKEN = re.compile(r"^[A-Za-z0-9._\-]+$")

_RETURN_ELEMENTS = {"requested", "all", "id-only", "header-only", "data-only",
                    "station-location-only", "latest-change-only"}

# Palabras clave reconocidas por cada función, con su validador de valor.
_KEYWORDS: Dict[Function, Dict[str, object]] = {
    Function.GET_CAP: {"dataVersion": _TOKEN},
    Function.GET_FROM_STORE: {
        "returnElements": _RETURN_ELEMENTS,
        "maxReturnNodes": "positive_int",
        "requestLatestValues": "positive_int",
        "requestObjectSelectionCapability": {"none", "true"},
        "requestPrivateGroupOnly": {"true", "false"},
        "intervalRangeInclusion": {"minimum-point", "whole-interval", "any-part"},
        "compressionMethod": {"none", "gzip"},
    },
    Function.ADD_TO_STORE: {"compressionMethod": {"none", "gzip"}},
    Function.UPDATE_IN_STORE: {"compressionMethod": {"none", "gzip"}},
    Function.DELETE_FROM_STORE: {"cascadedDelete": {"true", "false"}},
}


class OptionsError(ValueError):
    pass


def build_options(function: Function, options: Mapping[str, object] | None = None) -> str:
    """
    Serializa las opciones como 'k1=v1;k2=v2' sin espacios (§6.1.7).
    Rechaza palabras clave que la función no reconoce (-440) o valores inválidos (-441)
    antes de enviarlas al servidor.
    """
    if not options:
        return ""
    allowed = _KEYWORDS.get(function, {})
    parts = []
    for key, raw in options.items():
        if raw is None:
            continue
        value = str(raw).lower() if isinstance(raw, bool) else str(raw)
        rule = allowed.get(key)
        if rule is None:
            raise OptionsError(f"{function.value} no reconoce la opción '{key}' (-440)")
        if rule == "positive_int":
            if not value.isdigit() or int(value) <= 0:
                raise OptionsError(f"'{key}' requiere un entero mayor que cero (-441)")
        elif isinstance(rule, set):
            if value not in rule:
                raise OptionsError(f"Valor '{value}' inválido para '{key}' (-441)")
        elif not rule.match(value):
            raise OptionsError(f"Valor '{value}' inválido para '{key}' (-411)")
        parts.append(f"{key}={value}")
    return ";".join(parts)
