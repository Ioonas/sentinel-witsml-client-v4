"""Arrastrar archivos a la ventana: cada uno llega a su importador o la barra explica por qué no."""
import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl  # noqa: E402
from PySide6.QtGui import QDragEnterEvent, QDropEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402
from tests.ui.test_wits0_panels import app  # noqa: E402,F401
from features.channel_mapping.adapters.profile_files import ProfileFileError  # noqa: E402


@pytest.fixture
def window(app, tmp_path, monkeypatch):
    import main
    monkeypatch.setattr(main, "config_path", lambda: tmp_path / "c.json")
    return main.build_window()


def test_unsupported_file_explains_accepted_formats(window, tmp_path):
    import main
    message = main.handle_drop(window, [str(tmp_path / "tarjeta.xsd")])
    assert "No se importó" in message and ".json" in message and ".xlsx" in message


def test_survey_without_connection_gives_the_reason(window, tmp_path):
    import main
    message = main.handle_drop(window, [str(tmp_path / "encuesta.xlsx")])
    assert "conéctate al servidor" in message.lower()


def test_profile_file_goes_to_the_mapping_importer(window, tmp_path, monkeypatch):
    import main
    calls = []
    mapping = window.page("Mapeo de canales")
    monkeypatch.setattr(mapping, "import_path", lambda path: calls.append(path) or True)
    monkeypatch.setattr(main, "read_profiles", lambda path: object())
    main.handle_drop(window, [str(tmp_path / "perfiles.json")])
    assert calls == [str(tmp_path / "perfiles.json")]
    assert window.nav.currentItem().text() == "Mapeo de canales"


def test_csv_that_is_not_profiles_falls_back_to_survey(window, tmp_path, monkeypatch):
    import main
    def not_profiles(path):
        raise ProfileFileError("no es de perfiles")
    seen = []
    wmls = window.page("Servidor WMLS")
    monkeypatch.setattr(main, "read_profiles", not_profiles)
    monkeypatch.setattr(wmls, "import_survey", lambda path: seen.append(path) or "encuesta lista")
    assert main.handle_drop(window, [str(tmp_path / "datos.csv")]) == "encuesta lista"
    assert seen == [str(tmp_path / "datos.csv")]


def test_real_drop_event_reaches_the_window_handler(window, tmp_path):
    received = []
    window.drop_handler = lambda paths: received.append(paths) or "Recibido"
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(tmp_path / "perfiles.json"))])
    enter = QDragEnterEvent(QPointF(10, 10).toPoint(), Qt.DropAction.CopyAction, mime,
                            Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(window, enter)
    event = QDropEvent(QPointF(10, 10), Qt.DropAction.CopyAction, mime,
                       Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(window, event)
    assert received == [[str(tmp_path / "perfiles.json")]]
    assert window.status_label.text().startswith("Recibido")
