"""Una sola QApplication para toda la sesión de pruebas de interfaz.

Las fixtures `app` de cada módulo devuelven esta instancia. Si la creara una fixture de
módulo, se liberaría al terminar ese módulo y Qt fallaría al cerrar el proceso.
"""
import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication  # noqa: E402

_APP = QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _release_qt_objects():
    """Tras cada prueba se liberan los widgets que quedaron sin dueño, antes de la siguiente."""
    yield
    import gc
    gc.collect()
    _APP.processEvents()
