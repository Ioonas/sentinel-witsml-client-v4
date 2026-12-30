from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class ChannelMapping:
    id: Optional[int]
    connection_id: int
    tab_name: str
    raw_mnemonic: str
    source_raw_mnemonic: Optional[str]
    witsml_channel: str
    uom: str = "unitless"
    description: str = ""
    offset: float = 0.0
    is_index: int = 0
    depth_index: str = "Not Present"
    time_index: str = "Not Present"
    enabled: int = 1

    @property
    def offset_val(self) -> float:
        """Alias para compatibilidad con vistas y adaptadores."""
        return self.offset

    @property
    def is_remapped(self) -> bool:
        return bool(self.source_raw_mnemonic and self.source_raw_mnemonic != self.raw_mnemonic)

    @property
    def is_depth_master(self) -> bool:
        return self.depth_index == "Present"

    @property
    def is_time_master(self) -> bool:
        return self.time_index in ("Date Time", "Present")

@dataclass(frozen=True)
class ServiceProfileItem:
    wits0_code: str
    mnemonic: str
    uom: str
    description: str