"""Lectura del objeto de capacidades del servidor (capServers, API 1.4.1 §4.2.4)."""
from dataclasses import dataclass, field
from typing import Dict, Optional
from xml.etree import ElementTree


@dataclass(frozen=True)
class DataObjectCap:
    max_data_nodes: Optional[int] = None
    max_data_points: Optional[int] = None


@dataclass
class ServerCapabilities:
    name: str = ""
    vendor: str = ""
    version: str = ""
    schema_version: str = ""
    api_version: str = ""
    contact_email: str = ""
    change_detection_period: Optional[int] = None
    max_request_latest_values: Optional[int] = None
    cascaded_delete: bool = False
    support_uom_conversion: bool = False
    compression_method: str = ""
    growing_timeout: Dict[str, int] = field(default_factory=dict)
    functions: Dict[str, Dict[str, DataObjectCap]] = field(default_factory=dict)

    def supports(self, function: str, object_type: str | None = None) -> bool:
        if function not in self.functions:
            return False
        return object_type is None or object_type in self.functions[function]

    def limits(self, function: str, object_type: str) -> DataObjectCap:
        return self.functions.get(function, {}).get(object_type, DataObjectCap())


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _int(text: Optional[str]) -> Optional[int]:
    return int(text) if text and text.strip().lstrip("-").isdigit() else None


def parse_capabilities(xml: str) -> ServerCapabilities:
    root = ElementTree.fromstring(xml.encode("utf-8"))
    server = next((e for e in root.iter() if _local(e.tag) == "capServer"), None)
    if server is None:
        raise ValueError("CapabilitiesOut sin capServer")
    caps = ServerCapabilities(api_version=server.get("apiVers", ""))
    for child in server:
        tag, text = _local(child.tag), (child.text or "").strip()
        if tag == "name":
            caps.name = text
        elif tag == "vendor":
            caps.vendor = text
        elif tag == "version":
            caps.version = text
        elif tag == "schemaVersion":
            caps.schema_version = text
        elif tag == "contact":
            email = next((e for e in child if _local(e.tag) == "email"), None)
            caps.contact_email = (email.text or "").strip() if email is not None else ""
        elif tag == "changeDetectionPeriod":
            caps.change_detection_period = _int(text)
        elif tag == "maxRequestLatestValues":
            caps.max_request_latest_values = _int(text)
        elif tag == "cascadedDelete":
            caps.cascaded_delete = text.lower() == "true"
        elif tag == "supportUomConversion":
            caps.support_uom_conversion = text.lower() == "true"
        elif tag == "compressionMethod":
            caps.compression_method = text
        elif tag == "growingTimeoutPeriod":
            value = _int(text)
            if value is not None:
                caps.growing_timeout[child.get("dataObject", "")] = value
        elif tag == "function":
            objects: Dict[str, DataObjectCap] = {}
            for obj in child:
                if _local(obj.tag) == "dataObject":
                    objects[(obj.text or "").strip()] = DataObjectCap(
                        _int(obj.get("maxDataNodes")), _int(obj.get("maxDataPoints")))
            caps.functions[child.get("name", "")] = objects
    return caps
