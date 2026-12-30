"""
shared/presentation/__init__.py
Punto de exportación de componentes visuales compartidos de Sentinel-WITSML.
"""
from shared.presentation.widgets.hmi_status_badge import HmiStatusBadge, BadgeSeverity
from shared.presentation.widgets.segmented_filter import SegmentedPillFilter
from shared.presentation.dialogs.base_dialog import BaseIndustrialDialog

__all__ = [
    "HmiStatusBadge",
    "BadgeSeverity",
    "SegmentedPillFilter",
    "BaseIndustrialDialog",
]