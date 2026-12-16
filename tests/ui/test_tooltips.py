"""Regla de la app: todo botón visible lleva tooltip; los de solo ícono, también nombre accesible;
todo encabezado de tabla visible explica qué muestra."""
import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QAbstractButton, QApplication, QTableWidget  # noqa: E402


@pytest.fixture(scope="module")
def window(tmp_path_factory):
    import main
    app = QApplication.instance() or QApplication([])
    cfg = tmp_path_factory.mktemp("cfg")
    main.config_path = lambda: cfg / "config.json"
    w = main.build_window()
    w.resize(1280, 800)
    w.show()
    app.processEvents()
    return app, w


def _pages(w):
    for i in range(w.nav.count()):
        w.nav.setCurrentRow(i)
        QApplication.processEvents()
        yield w.nav.item(i).text(), w.pages.widget(i)


def test_every_visible_button_explains_itself(window):
    app, w = window
    missing = []
    for title, page in _pages(w):
        for b in page.findChildren(QAbstractButton):
            if not b.isVisibleTo(page) or b.metaObject().className() in ("QCheckBox", "QRadioButton"):
                continue
            if b.objectName().startswith("qt_") or b.property("crumb") or \
                    b.parent().metaObject().className() in ("QLineEdit", "QTabBar"):
                continue
            if not b.toolTip():
                missing.append(f"{title}: «{b.text() or b.accessibleName() or b.objectName()}»")
            elif not b.text() and not b.accessibleName():
                missing.append(f"{title}: ícono sin nombre accesible ({b.toolTip()[:30]})")
    assert not missing, "\n".join(missing)


def test_every_visible_table_header_has_a_tooltip(window):
    app, w = window
    missing = []
    for title, page in _pages(w):
        for t in page.findChildren(QTableWidget):
            if not t.isVisibleTo(page) or t.horizontalHeader().isHidden():
                continue
            for c in range(t.columnCount()):
                h = t.horizontalHeaderItem(c)
                if h is not None and h.text() and not h.toolTip() and not t.isColumnHidden(c):
                    missing.append(f"{title}: columna «{h.text()}»")
    assert not missing, "\n".join(missing)
