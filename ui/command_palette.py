"""Paleta de comandos (Ctrl+K): escribe parte del nombre o del grupo y Enter ejecuta el primer resultado."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout


class CommandPalette(QDialog):
    def __init__(self, commands, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Buscar comando")
        self.resize(520, 380)
        self._commands = list(commands)
        root = QVBoxLayout(self)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Escribe un comando…")
        self.search.setAccessibleName("Buscar comando")
        self._list = QListWidget()
        self._list.setAccessibleName("Comandos")
        self._list.setObjectName("Palette")
        root.addWidget(self.search)
        root.addWidget(self._list, 1)
        self.search.textChanged.connect(self._filter)
        self.search.returnPressed.connect(self._run_current)
        self._list.itemActivated.connect(lambda *_: self._run_current())
        self._filter("")

    def results(self) -> QListWidget:
        return self._list

    def _filter(self, text: str) -> None:
        words = text.strip().lower().split()
        self._list.clear()
        for command in self._commands:
            haystack = f"{command.title} {command.group}".lower()
            if all(word in haystack for word in words):
                # El atajo va en la fila: la paleta es donde se aprende; un tooltip no se ve.
                label = f"{command.title}  ·  {command.shortcut}" if command.shortcut else command.title
                item = QListWidgetItem(label)
                item.setData(Qt.ItemDataRole.UserRole, command)
                tip = command.group + (f" · {command.shortcut}" if command.shortcut else "")
                item.setToolTip(tip)
                self._list.addItem(item)
        if self._list.count():
            self._list.setCurrentRow(0)

    def _run_current(self) -> None:
        item = self._list.currentItem()
        if item is None:
            return
        command = item.data(Qt.ItemDataRole.UserRole)
        self.close()
        command.run()
