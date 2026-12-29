"""Buffer de la consola durante la pausa. Sin Qt: guarda líneas y cuenta las que se descartan."""
from collections import deque
from typing import Any, Deque, List, Tuple

CONSOLE_BUFFER_LINES = 10_000


class ConsoleBuffer:
    def __init__(self, limit: int = CONSOLE_BUFFER_LINES) -> None:
        self.limit = limit
        self._items: Deque[Any] = deque(maxlen=limit)
        self._omitted = 0

    def add(self, item: Any) -> None:
        if len(self._items) == self.limit:
            self._omitted += 1  # el más viejo sale; se cuenta para avisar en la consola
        self._items.append(item)

    def __len__(self) -> int:
        return len(self._items)

    def drain(self) -> Tuple[List[Any], int]:
        """Devuelve (líneas en orden, cuántas se omitieron) y vacía el buffer."""
        items, omitted = list(self._items), self._omitted
        self.clear()
        return items, omitted

    def clear(self) -> None:
        self._items.clear()
        self._omitted = 0
