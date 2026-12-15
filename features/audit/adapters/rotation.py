"""Rotación por tamaño compartida por los archivos de auditoría: archivo, .1 … .keep."""
from pathlib import Path


def rotate(path: Path, keep: int) -> None:
    oldest = path.with_name(f"{path.name}.{keep}")
    if oldest.exists():
        oldest.unlink()
    for i in range(keep - 1, 0, -1):
        src = path.with_name(f"{path.name}.{i}")
        if src.exists():
            src.replace(path.with_name(f"{path.name}.{i + 1}"))
    path.replace(path.with_name(f"{path.name}.1"))


def files_newest_first(path: Path, keep: int):
    return [path] + [path.with_name(f"{path.name}.{i}") for i in range(1, keep + 1)]
