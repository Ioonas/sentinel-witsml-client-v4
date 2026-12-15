"""
Compresión por antigüedad de los archivos de auditoría.

Las líneas más viejas que N días pasan a `<prefijo>-AAAA-MM.jsonl.gz` (un miembro
gzip nuevo por pasada: gzip admite concatenarlos) y salen del archivo vivo y de
sus rotados. Primero se escribe el .gz y después se reescribe el archivo vivo: un
corte a medias puede repetir una línea en el .gz, nunca perderla. Los .gz no se
borran solos. Una línea ilegible se queda donde está.
"""
import gzip
import json
import logging
import re
import zlib
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, Iterator, List

log = logging.getLogger(__name__)


def _when(line: str):
    try:
        value = json.loads(line).get("time", "")
        when = datetime.fromisoformat(value)
    except (ValueError, TypeError, AttributeError):
        return None
    return when if when.tzinfo else when.astimezone()


def compress_older_than(path: Path, days: int, now: datetime, prefix: str) -> int:
    """Mueve a .gz mensuales las líneas de path (y sus rotados) más viejas que `days`. Devuelve cuántas."""
    path = Path(path)
    cutoff = now - timedelta(days=days)
    files = sorted(path.parent.glob(f"{path.name}.*"), key=lambda p: p.name, reverse=True)
    files = [p for p in files if p.suffix[1:].isdigit()] + [path]
    moved = 0
    for file in files:
        if not file.exists():
            continue
        keep: List[str] = []
        months: Dict[str, List[str]] = defaultdict(list)
        for line in file.read_text(encoding="utf-8").splitlines():
            when = _when(line)
            if when is not None and when < cutoff:
                months[when.strftime("%Y-%m")].append(line)
            else:
                keep.append(line)
        if not months:
            continue
        for month, lines in months.items():
            with gzip.open(path.parent / f"{prefix}-{month}.jsonl.gz", "ab") as gz:
                gz.write(("\n".join(lines) + "\n").encode("utf-8"))
            moved += len(lines)
        if keep or file == path:
            tmp = file.with_name(file.name + ".tmp")
            tmp.write_text("".join(f"{x}\n" for x in keep), encoding="utf-8")
            tmp.replace(file)
        else:
            file.unlink()
    return moved


def archive_files(folder: Path, prefix: str) -> List[Path]:
    pattern = re.compile(rf"^{re.escape(prefix)}-\d{{4}}-\d{{2}}\.jsonl\.gz$")
    return sorted(p for p in Path(folder).glob(f"{prefix}-*.jsonl.gz") if pattern.match(p.name))


def read_archives(folder: Path, prefix: str) -> Iterator[dict]:
    """Recorre los .gz del prefijo, del mes más viejo al más nuevo; tolera un archivo truncado."""
    for path in archive_files(folder, prefix):
        try:
            with gzip.open(path, "rt", encoding="utf-8") as f:
                for line in f:
                    try:
                        yield json.loads(line)
                    except ValueError:
                        continue
        except (EOFError, OSError, zlib.error) as exc:
            log.warning("Archivo de auditoría %s incompleto: %s", path.name, exc)
