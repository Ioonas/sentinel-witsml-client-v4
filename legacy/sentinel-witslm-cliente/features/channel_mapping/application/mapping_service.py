from typing import List, Optional, Dict, Any, Tuple
from features.channel_mapping.domain.models import ChannelMapping
from features.channel_mapping.ports.mapping_repository import MappingRepositoryPort
from features.channel_mapping.ports.mapping_file_storage import MappingFileStoragePort
from features.channel_mapping.domain.catalogs import (
    DEFAULT_WITS0_CATALOG,
    is_time_channel,
    get_mnemonic_description
)
from shared.domain.uom import validate_uom
from shared.licensing.domain.models import LicenseAccessDeniedError, SystemModule


def normalize_channel_code(raw_code: str) -> str:
    if not raw_code:
        return ""
    digits = "".join(ch for ch in str(raw_code).replace(".", "").strip() if ch.isdigit())
    return digits.zfill(4) if digits else ""


class MappingService:
    """Caso de uso orquestador para mapeo de canales, exclusividad de índices y persistencia."""

    def __init__(
        self,
        repository: MappingRepositoryPort,
        file_storage: MappingFileStoragePort,
        license_service=None,
    ):
        self.repo = repository
        self.file_storage = file_storage
        self.license_service = license_service

    def _ensure_module(self, module: SystemModule) -> None:
        if self.license_service is None:
            return
        if not self.license_service.is_module_active(module.value):
            raise LicenseAccessDeniedError(
                module_name=module.value,
                message=(
                    f"La operación requiere el módulo '{module.value}' "
                    "activo en su licencia."
                ),
            )

    def get_mappings_for_tab(self, connection_id: int, tab_name: str) -> List[ChannelMapping]:
        return self.repo.get_mappings(connection_id, tab_name)

    def resolve_channel_metadata(self, code: str) -> Dict[str, str]:
        clean_code = normalize_channel_code(code)
        if clean_code in DEFAULT_WITS0_CATALOG:
            mnem, raw_uom = DEFAULT_WITS0_CATALOG[clean_code]
        else:
            mnem = f"WITS_{clean_code}"
            raw_uom = "unitless"

        _, valid_uom = validate_uom(raw_uom)
        desc = get_mnemonic_description(mnem)
        if desc == "Mnemónico personalizado":
            desc = f"Canal WITS {clean_code}"

        if clean_code in ("0108", "0110", "0111") or mnem in ("DMEA", "DBTM", "DVER", "DEPTH"):
            idx_role = "depth"
        elif is_time_channel(clean_code, mnem, valid_uom):
            idx_role = "time"
        else:
            idx_role = "none"

        return {"witsml": mnem, "uom": valid_uom, "desc": desc, "index": idx_role}

    def save_tab_mappings(self, connection_id: int, tab_name: str, mappings: List[ChannelMapping]) -> None:
        has_depth_master = False
        has_time_master = False
        clean_mappings: List[ChannelMapping] = []

        # Rastrear el routing existente para permitir conservarlo o retirarlo
        # incluso si la licencia expiró; solo se bloquea alta/cambio de routing.
        existing_routing: Dict[str, str] = {}
        try:
            for old_mapping in self.repo.get_mappings(connection_id, tab_name):
                old_raw = normalize_channel_code(old_mapping.raw_mnemonic)
                old_src = normalize_channel_code(old_mapping.source_raw_mnemonic or "")
                if old_raw and old_src and old_src != old_raw:
                    existing_routing[old_raw] = old_src
        except Exception:
            existing_routing = {}

        # 1. Normalizar y validar todo antes de tocar la base de datos.
        for m in mappings:
            d_idx = m.depth_index
            t_idx = m.time_index
            is_idx = 0

            # Exclusividad del índice de profundidad primario
            if d_idx == "Present":
                if not has_depth_master:
                    has_depth_master = True
                    is_idx = 1
                else:
                    d_idx = "Not Present"

            # Exclusividad del índice de tiempo primario
            if t_idx in ("Date Time", "Present"):
                if not has_time_master:
                    has_time_master = True
                    is_idx = 1
                else:
                    t_idx = "Not Present"

            clean_mapping = ChannelMapping(
                id=None,
                connection_id=connection_id,
                tab_name=tab_name,
                raw_mnemonic=normalize_channel_code(m.raw_mnemonic),
                source_raw_mnemonic=normalize_channel_code(m.source_raw_mnemonic) if m.source_raw_mnemonic else None,
                witsml_channel=m.witsml_channel,
                uom=m.uom or "unitless",
                description=m.description,
                offset=float(m.offset or 0.0),
                is_index=is_idx,
                depth_index=d_idx,
                time_index=t_idx,
                enabled=m.enabled
            )
            if not clean_mapping.raw_mnemonic:
                raise ValueError("El código WITS0 del canal no puede estar vacío.")

            if clean_mapping.is_remapped:
                new_source = normalize_channel_code(clean_mapping.source_raw_mnemonic or "")
                if existing_routing.get(clean_mapping.raw_mnemonic) != new_source:
                    self._ensure_module(SystemModule.ADVANCED_ROUTING)

            clean_mappings.append(clean_mapping)

        if has_depth_master and has_time_master:
            raise ValueError(
                "Un log WITSML no puede tener índice de profundidad y de tiempo a la vez."
            )

        # 2. Reemplazo atómico cuando el adaptador lo soporta.
        if hasattr(self.repo, "replace_tab_mappings"):
            self.repo.replace_tab_mappings(connection_id, tab_name, clean_mappings)
            return

        # 3. Compatibilidad con repositorios simples: borrar y restaurar ante fallo.
        previous = self.repo.get_mappings(connection_id, tab_name)
        self.repo.delete_mappings_by_tab(connection_id, tab_name)
        try:
            for mapping in clean_mappings:
                self.repo.save_mapping(mapping)
        except Exception:
            try:
                self.repo.delete_mappings_by_tab(connection_id, tab_name)
                for old_mapping in previous:
                    self.repo.save_mapping(old_mapping)
            except Exception:
                pass
            raise

    def export_tab(self, file_path: str, tab_name: str, channels: List[Dict[str, Any]]) -> bool:
        return self.file_storage.export_mappings(file_path, tab_name, channels)

    def import_tab(self, file_path: str) -> Tuple[bool, str, Dict[str, Any]]:
        return self.file_storage.import_mappings(file_path)

    def get_tabs(self, connection_id: int) -> List[str]:
        return self.repo.get_connection_tabs(connection_id)

    def save_tabs(self, connection_id: int, tab_names: List[str]) -> None:
        self.repo.save_connection_tabs(connection_id, tab_names)

    def rename_tab(self, connection_id: int, old_name: str, new_name: str) -> bool:
        """
        Renombra de forma atómica y segura una pestaña y sus mapeos,
        impidiendo colisiones de nombres dentro de la misma conexión.
        """
        old_clean = old_name.strip()
        new_clean = new_name.strip()

        if not old_clean or not new_clean:
            return False
        if old_clean == new_clean:
            return True

        current_tabs = self.get_tabs(connection_id)
        if new_clean in current_tabs:
            return False  # Ya existe una pestaña con ese nombre

        return self.repo.rename_connection_tab(connection_id, old_clean, new_clean)

    def delete_tab(self, connection_id: int, tab_name: str) -> None:
        self.repo.delete_connection_tab(connection_id, tab_name)