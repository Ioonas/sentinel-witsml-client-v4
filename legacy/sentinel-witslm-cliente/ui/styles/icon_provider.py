"""
ui/styles/icon_provider.py
Proveedor reactivo de iconos vectoriales con caché LRU y fallback seguro ante dependencias ausentes.
"""
from typing import Dict, Tuple, Optional, Union
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QStyle

from ui.styles.icons import AppIcon
from ui.styles.tokens import ThemeTokens

try:
    import qtawesome as qta
    HAS_QTAWESOME = True
except (ImportError, ModuleNotFoundError):
    qta = None
    HAS_QTAWESOME = False


class IconProvider:
    """Fachada centralizada de iconografía para Sentinel-WITSML."""
    _cache: Dict[Tuple[str, str, float], QIcon] = {}

    @classmethod
    def get_icon(
        cls,
        icon_ref: Union[AppIcon, str],
        color: Optional[str] = None,
        scale_factor: float = 1.0,
        tokens: Optional[ThemeTokens] = None
    ) -> QIcon:
        icon_name = icon_ref.value if isinstance(icon_ref, AppIcon) else str(icon_ref)
        resolved_color = color
        if resolved_color is None and tokens is not None:
            resolved_color = tokens.text_primary

        cache_key = (icon_name, resolved_color or "", scale_factor)
        if cache_key in cls._cache:
            return cls._cache[cache_key]

        icon = QIcon()
        if HAS_QTAWESOME and qta is not None:
            options = {}
            if resolved_color:
                options["color"] = resolved_color
            if scale_factor != 1.0:
                options["scale_factor"] = scale_factor
            try:
                icon = qta.icon(icon_name, **options)
            except Exception:
                icon = cls._get_standard_fallback(icon_name)
        else:
            icon = cls._get_standard_fallback(icon_name)

        cls._cache[cache_key] = icon
        return icon

    @classmethod
    def _get_standard_fallback(cls, icon_name: str) -> QIcon:
        app = QApplication.instance()
        if not app:
            return QIcon()
        style = app.style()
        if not style:
            return QIcon()

        if "save" in icon_name:
            return style.standardIcon(QStyle.StandardPixmap.SP_DialogSaveButton)
        elif "trash" in icon_name or "times" in icon_name:
            return style.standardIcon(QStyle.StandardPixmap.SP_TrashIcon)
        elif "play" in icon_name:
            return style.standardIcon(QStyle.StandardPixmap.SP_MediaPlay)
        elif "stop" in icon_name:
            return style.standardIcon(QStyle.StandardPixmap.SP_MediaStop)
        elif "refresh" in icon_name or "sync" in icon_name:
            return style.standardIcon(QStyle.StandardPixmap.SP_BrowserReload)
        elif "folder" in icon_name or "file" in icon_name:
            return style.standardIcon(QStyle.StandardPixmap.SP_DialogOpenButton)
        elif "exclamation" in icon_name:
            return style.standardIcon(QStyle.StandardPixmap.SP_MessageBoxWarning)
        return QIcon()

    @classmethod
    def get_status_icon(
        cls,
        status: str,
        tokens: ThemeTokens,
        scale_factor: float = 1.0
    ) -> QIcon:
        mapping = {
            "success": (AppIcon.STATE_SUCCESS, tokens.semantic_success),
            "warning": (AppIcon.STATE_WARNING, tokens.semantic_warning),
            "error": (AppIcon.STATE_ERROR, tokens.semantic_error),
            "info": (AppIcon.LIVE_TELEMETRY, tokens.semantic_info),
            "pending": (AppIcon.ACTION_REFRESH, tokens.semantic_pending),
        }
        icon_key, color_val = mapping.get(status.lower(), (AppIcon.LIVE_TELEMETRY, tokens.text_secondary))
        return cls.get_icon(icon_key, color=color_val, scale_factor=scale_factor)

    @classmethod
    def clear_cache(cls) -> None:
        cls._cache.clear()