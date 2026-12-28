"""Ventana principal: navegación lateral y secciones de la aplicación."""
from typing import List, Tuple

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from ui.icons import icon
from PySide6.QtWidgets import (
    QMessageBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMainWindow,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from shared.app_metadata import APP_NAME, APP_VERSION
from ui import layout_memory
from ui.global_status import StatusIndicators
from shared.timefmt import local_offset


def placeholder(title: str, text: str) -> QWidget:
    page = QWidget()
    layout = QVBoxLayout(page)
    layout.setContentsMargins(16, 16, 16, 16)
    heading = QLabel(title)
    heading.setObjectName("Title")
    body = QLabel(text)
    body.setObjectName("Muted")
    body.setWordWrap(True)
    layout.addWidget(heading)
    layout.addWidget(body)
    layout.addStretch(1)
    return page



_NAV = {  # ícono y qué se hace en cada sección
    "Servidor WMLS": ("server", "Explora el servidor: pozos, wellbores, logs, trayectorias y mudLogs, y dibújalos"),
    "Transmisión": ("send", "Fuente → mapeo → canales → servidores, con el estado de cada destino y su cola"),
    "Fuentes WITS0": ("radio-tower", "Conexiones de los equipos WITS0 y la consola de tramas recibidas"),
    "Mapeo de canales": ("shuffle", "Perfiles que convierten códigos WITS0 en curvas WITSML"),
    "Auditoría": ("clipboard-list", "Cada operación con el servidor, sus errores y cómo corregirlos"),
    "Configuración": ("settings", "Servidores, cola, tema y datos de la app"),
}

class MainWindow(QMainWindow):
    def __init__(self, sections: List[Tuple[str, QWidget]]) -> None:
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} {APP_VERSION}")
        self.resize(1280, 800)
        central = QWidget()
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.nav = QListWidget()
        self.nav.setObjectName("Nav")
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.pages = QStackedWidget()
        for name, widget in sections:
            self.nav.addItem(name)
            item = self.nav.item(self.nav.count() - 1)
            if name in _NAV:
                glyph, tip = _NAV[name]
                item.setIcon(icon(glyph))
                item.setToolTip(tip)
            self.pages.addWidget(widget)
        self.nav.setIconSize(QSize(18, 18))
        # Ancho según el texto: con letra grande del sistema no se corta ni aparece barra horizontal.
        self.nav.setFixedWidth(max(200, self.nav.sizeHintForColumn(0) + 56))
        self.nav.currentRowChanged.connect(self._navigate)
        self.nav.setCurrentRow(0)
        layout.addWidget(self.nav)
        layout.addWidget(self.pages, 1)
        self.setCentralWidget(central)
        self.status_label = QLabel()
        self.statusBar().addWidget(self.status_label, 1)
        self.indicators = StatusIndicators()  # semáforos, tramas/s, último dato y backpressure
        self.statusBar().addPermanentWidget(self.indicators)
        self.queue_label = QLabel()  # uso de la cola en disco; color según el nivel de alerta
        self.queue_label.hide()
        self.statusBar().addPermanentWidget(self.queue_label)
        self.set_status("Listo")
        self.setAcceptDrops(True)  # arrastrar archivos a la ventana los importa
        self.drop_handler = None  # lo reemplaza la composición raíz: recibe rutas y devuelve un mensaje
        self.running_sources = lambda: []  # lo reemplaza la composición raíz
        self.queued_rows = lambda: 0

    def section_commands(self):
        """Un comando por sección de la barra lateral: Ctrl+1 a Ctrl+9, en el orden de la barra."""
        from ui.commands import Command
        out = []
        for i in range(self.nav.count()):
            name = self.nav.item(i).text()
            shortcut = f"Ctrl+{i + 1}" if i < 9 else ""
            out.append(Command(f"Ir a {name}", "Vista", shortcut, lambda i=i: self.nav.setCurrentRow(i)))
        return out

    def install_commands(self, commands) -> None:
        """Reemplaza la barra de menús con estos comandos y los deja disponibles en la paleta (Ctrl+K)."""
        from ui.commands import ordered_groups
        self._commands = list(commands)
        bar = self.menuBar()
        bar.clear()
        for group in ordered_groups(self._commands):
            menu = bar.addMenu(group)
            for command in (c for c in self._commands if c.group == group):
                action = QAction(command.title, self)
                if command.shortcut:
                    action.setShortcut(QKeySequence(command.shortcut))
                action.triggered.connect(lambda _checked=False, c=command: c.run())
                menu.addAction(action)
        if not hasattr(self, "_palette_key"):
            self._palette_key = QShortcut(QKeySequence("Ctrl+K"), self)
            self._palette_key.activated.connect(self.open_palette)

    def open_palette(self) -> None:
        from ui.command_palette import CommandPalette
        self._palette = CommandPalette(getattr(self, "_commands", []), self)
        self._palette.show()
        self._palette.activateWindow()
        self._palette.search.setFocus()

    def go_to(self, title: str) -> None:
        """Abre una sección por su título en la barra lateral."""
        for i in range(self.nav.count()):
            if self.nav.item(i).text() == title:
                self.nav.setCurrentRow(i)
                return
        raise KeyError(title)

    def dragEnterEvent(self, event) -> None:  # noqa: N802 - API de Qt
        if self.drop_handler and event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event) -> None:  # noqa: N802 - API de Qt
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        event.acceptProposedAction()
        if self.drop_handler and paths:
            message = self.drop_handler(paths)
            if message:
                self.set_status(message)

    def page(self, title: str):
        """Sección por su título en la barra lateral."""
        for i in range(self.nav.count()):
            if self.nav.item(i).text() == title:
                return self.pages.widget(i)
        raise KeyError(title)

    def set_queue(self, text: str, level: str) -> None:
        self.queue_label.setText(text)
        self.queue_label.setObjectName({"normal": "Muted", "aviso": "Warning", "alto": "Warning"}.get(level, "Error"))
        self.queue_label.style().unpolish(self.queue_label)
        self.queue_label.style().polish(self.queue_label)
        self.queue_label.setVisible(level != "normal" or "0 B" not in text)

    def set_status(self, text: str) -> None:
        self.status_label.setText(f"{text}  ·  Hora local UTC{local_offset()}")

    def _navigate(self, row: int) -> None:
        """Cambia de sección salvo que la actual tenga cambios sin guardar y la persona se quede."""
        current = self.pages.currentWidget()
        if row != self.pages.currentIndex() and hasattr(current, "can_leave") and not current.can_leave():
            self.nav.blockSignals(True)
            self.nav.setCurrentRow(self.pages.currentIndex())
            self.nav.blockSignals(False)
            return
        self.pages.setCurrentIndex(row)

    def confirm_close(self) -> bool:
        current = self.pages.currentWidget()
        if hasattr(current, "can_leave") and not current.can_leave():
            return False
        names = self.running_sources()
        queued = self.queued_rows()
        tail = (f"\n\n{queued:,} filas quedan en la cola en disco y se enviarán al volver a abrir la app."
                .replace(",", " ") if queued else "")
        if not names:
            if queued:
                QMessageBox.information(self, "Datos en cola", tail.strip())
            return True
        answer = QMessageBox.question(
            self, "Fuentes activas",
            (f"La fuente {names[0]} está recibiendo datos.\n\n" if len(names) == 1 else
             f"Hay {len(names)} fuentes recibiendo datos: {', '.join(names)}.\n\n") +
            "Al cerrar, la recepción se detiene; lo que no alcance a enviarse queda guardado en la cola en disco. "
            "¿Cerrar de todos modos?" + tail,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
        return answer == QMessageBox.StandardButton.Yes

    def closeEvent(self, event) -> None:  # noqa: N802 (API de Qt)
        if self.confirm_close():
            layout_memory.save_all()
            event.accept()
        else:
            event.ignore()
