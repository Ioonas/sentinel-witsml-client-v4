"""Memoria de diseño: tamaño de la ventana y divisores de los paneles entre sesiones.

Se guarda en `layout.json`, junto a `config.json`. Sin archivo configurado (pruebas, vistas sueltas) no
hace nada, así que los paneles no dependen de ella para funcionar. Si el archivo no se puede leer o
escribir, la app arranca con el diseño por omisión y sin errores.
"""
import json
from pathlib import Path
from typing import Dict, Optional

from PySide6.QtCore import QByteArray, QPoint
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QAbstractButton, QHeaderView, QSplitter, QWidget

_path: Optional[Path] = None
_tracked: Dict[str, QWidget] = {}
_flags: Dict[str, QAbstractButton] = {}
DEFAULT_WINDOW = (1280, 720)


def use(path: Optional[Path]) -> None:
    global _path
    _path = path


def _load() -> dict:
    if _path is None or not _path.exists():
        return {}
    try:
        data = json.loads(_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _on_some_screen(rect) -> bool:
    return any(screen.availableGeometry().intersects(rect) for screen in QGuiApplication.screens())


def _center(window: QWidget) -> None:
    screen = QGuiApplication.primaryScreen()
    if screen is None:
        return
    area = screen.availableGeometry()
    w, h = min(DEFAULT_WINDOW[0], area.width()), min(DEFAULT_WINDOW[1], area.height())
    window.resize(w, h)
    window.move(QPoint(area.center().x() - w // 2, area.center().y() - h // 2))


def remember_window(key: str, window: QWidget) -> None:
    """Restaura la geometría guardada (si la hay) y la recuerda al guardar. Si cae fuera de toda
    pantalla (por ejemplo, un monitor desconectado), la centra en la pantalla principal."""
    _tracked[key] = window
    raw = _load().get(key)
    if isinstance(raw, str) and raw:
        window.restoreGeometry(QByteArray.fromBase64(raw.encode("ascii")))
        if not _on_some_screen(window.frameGeometry()):
            _center(window)


def remember_splitter(key: str, splitter: QSplitter) -> None:
    """Restaura los tamaños del divisor guardados y los recuerda al guardar."""
    _tracked[key] = splitter
    sizes = _load().get(key)
    if isinstance(sizes, list) and len(sizes) == splitter.count() and all(isinstance(s, int) for s in sizes):
        splitter.setSizes(sizes)


def remember_header(key: str, header: QHeaderView) -> None:
    """Ancho y orden de las columnas. Si hay un ancho guardado, esas columnas dejan de ajustarse solas
    al contenido: lo que el operador ajustó se respeta. Sin guardado, la tabla se ajusta como antes."""
    _tracked[key] = header
    raw = _load().get(key)
    if isinstance(raw, str) and raw and header.restoreState(QByteArray.fromBase64(raw.encode("ascii"))):
        for column in range(header.count()):
            if header.sectionResizeMode(column) == QHeaderView.ResizeMode.ResizeToContents:
                header.setSectionResizeMode(column, QHeaderView.ResizeMode.Interactive)


def remember_flag(key: str, button: QAbstractButton, default: bool) -> None:
    """Estado de una casilla (marcada o no) entre sesiones. Sin guardado, usa `default`."""
    _flags[key] = button
    saved = _load().get(key)
    button.setChecked(saved if isinstance(saved, bool) else default)


def save_all() -> None:
    """Escribe el diseño de los widgets recordados. Los que ya se destruyeron se omiten."""
    if _path is None:
        return
    data = dict(_load())
    for key, widget in list(_tracked.items()):
        try:
            if isinstance(widget, QSplitter):
                sizes = widget.sizes()
                if sizes:
                    data[key] = sizes
            elif isinstance(widget, QHeaderView):
                data[key] = bytes(widget.saveState().toBase64()).decode("ascii")
            else:
                data[key] = bytes(widget.saveGeometry().toBase64()).decode("ascii")
        except RuntimeError:  # el widget ya no existe en C++
            continue
    for key, button in list(_flags.items()):
        try:
            data[key] = bool(button.isChecked())
        except RuntimeError:
            continue
    try:
        _path.parent.mkdir(parents=True, exist_ok=True)
        tmp = _path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(_path)
    except OSError:
        pass  # sin diseño guardado la app sigue igual; no debe impedir cerrar
