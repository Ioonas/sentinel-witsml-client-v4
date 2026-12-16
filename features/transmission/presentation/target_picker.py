"""
Selector de pozo, wellbore y log en el servidor del destino (GetFromStore), con
alta de pozo y wellbore y log nuevo (se crea al primer envío). Sin UID a mano.
"""
from typing import Optional, Tuple

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QGridLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from features.transmission.domain.uids import uid_from_name

_UID = Qt.ItemDataRole.UserRole
_NAME = Qt.ItemDataRole.UserRole + 1
NEW_LOG = "＋ Log nuevo…"


def _item(uid: str, name: str) -> QListWidgetItem:
    item = QListWidgetItem(f"{name}  ·  {uid}" if name and name != uid else uid)
    item.setData(_UID, uid)
    item.setData(_NAME, name or uid)
    item.setToolTip(f"UID {uid}")
    return item


class TargetPicker(QDialog):
    def __init__(self, parent: Optional[QWidget], controller, server: str,
                 current: Tuple[str, str, str] = ("", "", ""), profile_name: str = "") -> None:
        super().__init__(parent)
        self.c, self.server, self.profile_name = controller, server, profile_name
        self._creating = False
        self._want = list(current)  # se preselecciona lo que el destino ya tenía
        self.setWindowTitle("Elegir pozo, wellbore y log")
        self.resize(880, 460)
        root = QVBoxLayout(self)
        where = QLabel(f"Servidor: {self.c.server(server).label() if server and self.c.server(server) else 'Conexión del panel Servidor WMLS'}")
        where.setObjectName("Muted")
        root.addWidget(where)
        grid = QGridLayout()
        self.wells, self.wellbores, self.logs = QListWidget(), QListWidget(), QListWidget()
        for lst in (self.wells, self.wellbores, self.logs):  # nombres largos: se ajustan, no se desplazan
            lst.setWordWrap(True)
            lst.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.new_well_btn, self.new_wellbore_btn = QPushButton("Nuevo pozo…"), QPushButton("Nuevo wellbore…")
        for col, (title, lst, btn) in enumerate((("Pozos", self.wells, self.new_well_btn),
                                                  ("Wellbores", self.wellbores, self.new_wellbore_btn),
                                                  ("Logs", self.logs, None))):
            head = QLabel(title)
            head.setObjectName("SectionTitle")
            grid.addWidget(head, 0, col)
            grid.addWidget(lst, 1, col)
            if btn is not None:
                grid.addWidget(btn, 2, col)
        self.new_log_name = QLineEdit()
        self.new_log_name.setPlaceholderText("Nombre del log nuevo")
        self.new_log_name.setEnabled(False)
        grid.addWidget(self.new_log_name, 2, 2)
        root.addLayout(grid, 1)
        self.error_label = QLabel()
        self.error_label.setObjectName("Error")
        self.error_label.setWordWrap(True)
        self.status = QLabel("Cargando pozos…")
        self.status.setObjectName("Muted")
        root.addWidget(self.status)
        root.addWidget(self.error_label)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.ok_btn = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.ok_btn.setText("Usar esta ubicación")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        self.wells.currentItemChanged.connect(lambda *_: self._load_wellbores())
        self.wellbores.currentItemChanged.connect(lambda *_: self._load_logs())
        self.logs.currentItemChanged.connect(lambda *_: self._log_changed())
        self.new_log_name.textChanged.connect(self._update)
        self.new_well_btn.clicked.connect(self.new_well)
        self.new_wellbore_btn.clicked.connect(self.new_wellbore)
        self._load_wells()

    # ---- carga ------------------------------------------------------------------

    def _fill(self, lst: QListWidget, result, want: str, extra: Optional[QListWidgetItem] = None) -> bool:
        lst.blockSignals(True)
        lst.clear()
        if isinstance(result, str):
            lst.blockSignals(False)
            self.error_label.setText(result)
            self.status.clear()
            self._update()
            return False
        self.error_label.clear()
        if extra is not None:
            lst.addItem(extra)
        for uid, name in sorted(result, key=lambda x: (x[1] or x[0]).lower()):
            lst.addItem(_item(uid, name))
        lst.blockSignals(False)
        for i in range(lst.count()):
            if want and lst.item(i).data(_UID) == want:
                lst.setCurrentRow(i)
                break
        return True

    def _load_wells(self, select: str = "") -> None:
        self.c.browse(self.server, "well", (), lambda r: self._wells_loaded(r, select or self._want[0]))

    def _wells_loaded(self, result, want: str) -> None:
        if self._fill(self.wells, result, want):
            self.status.setText(f"{self.wells.count()} pozos" if self.wells.count() else
                                "La cuenta no ve pozos en este servidor: crea uno con «Nuevo pozo…».")
        self._update()

    def _load_wellbores(self, select: str = "") -> None:
        self.wellbores.clear()
        self.logs.clear()
        well = self._uid(self.wells)
        if well:
            self.c.browse(self.server, "wellbore", (well,),
                          lambda r: self._fill(self.wellbores, r, select or self._want[1]) and self._update())
        self._update()

    def _load_logs(self) -> None:
        self.logs.clear()
        well, wellbore = self._uid(self.wells), self._uid(self.wellbores)
        if well and wellbore:
            new = QListWidgetItem(NEW_LOG)
            new.setData(_UID, "")
            self.c.browse(self.server, "log", (well, wellbore),
                          lambda r: self._fill(self.logs, r, self._want[2], new) and self._update())
        self._update()

    # ---- altas --------------------------------------------------------------------

    def _existing(self, lst: QListWidget):
        return {lst.item(i).data(_UID) for i in range(lst.count())}

    def new_well(self) -> None:
        name, ok = QInputDialog.getText(self, "Nuevo pozo", "Nombre del pozo")
        if not ok or not name.strip():
            return
        uid = uid_from_name(name.strip(), self._existing(self.wells), "pozo")
        self.status.setText(f"Creando el pozo {uid}…")
        self.c.create_well(self.server, uid, name.strip(),
                           lambda r: self._created(r, lambda: self._load_wells(uid)))

    def new_wellbore(self) -> None:
        well = self._uid(self.wells)
        if not well:
            return
        name, ok = QInputDialog.getText(self, "Nuevo wellbore", f"Nombre del wellbore en {self._name(self.wells)}")
        if not ok or not name.strip():
            return
        uid = uid_from_name(name.strip(), self._existing(self.wellbores), "wellbore")
        self.status.setText(f"Creando el wellbore {uid}…")
        self.c.create_wellbore(self.server, well, uid, name.strip(), self._name(self.wells),
                               lambda r: self._created(r, lambda: self._load_wellbores(uid)))

    def _created(self, result, reload) -> None:
        if isinstance(result, str):
            self.error_label.setText(result)
            self.status.clear()
            return
        reload()

    # ---- selección -------------------------------------------------------------------

    @staticmethod
    def _uid(lst: QListWidget) -> str:
        item = lst.currentItem()
        return item.data(_UID) or "" if item else ""

    @staticmethod
    def _name(lst: QListWidget) -> str:
        item = lst.currentItem()
        return (item.data(_NAME) or "") if item else ""

    def _log_changed(self) -> None:
        is_new = self.logs.currentItem() is not None and not self._uid(self.logs)
        self.new_log_name.setEnabled(is_new)
        if is_new:
            self.new_log_name.setFocus()
        self._update()

    def selection(self) -> Tuple[str, str, str, str, str, str]:
        """(pozo, wellbore, uid del log, nombre del log, nombre del pozo, nombre del wellbore)."""
        if getattr(self, "_final", None):
            return self._final
        log_uid, log_name = self._uid(self.logs), self._name(self.logs)
        if self.logs.currentItem() is not None and not log_uid:
            log_name = self.new_log_name.text().strip()
            log_uid = uid_from_name(log_name, self._existing(self.logs) - {""}) if log_name else ""
        return (self._uid(self.wells), self._uid(self.wellbores), log_uid, log_name,
                self._name(self.wells), self._name(self.wellbores))

    def _is_new_log(self) -> bool:
        return self.logs.currentItem() is not None and not self._uid(self.logs)

    def _update(self) -> None:
        well, wellbore, log, *_ = self.selection()
        self.new_wellbore_btn.setEnabled(bool(well))
        new = self._is_new_log() and bool(self.profile_name)
        self.ok_btn.setText("Crear log y usarlo" if new else "Usar esta ubicación")
        self.ok_btn.setEnabled(bool(well and wellbore and log) and not self.error_label.text() and not self._creating)

    def accept(self) -> None:
        """Con «Log nuevo» y un perfil, el log se crea en el servidor antes de cerrar (con todas sus curvas)."""
        if not (self._is_new_log() and self.profile_name):
            super().accept()
            return
        well, wellbore, log, log_name, name_well, name_wellbore = self.selection()
        self._creating = True
        self.status.setText(f"Creando el log {log}…")
        self._update()

        def done(result) -> None:
            self._creating = False
            if result is True:
                # La selección queda fija: quien abrió el selector la lee justo después de cerrarlo.
                self._final = (well, wellbore, log, log_name, name_well, name_wellbore)
                self.status.setText(f"Log {log} creado.")
                QDialog.accept(self)
            else:
                self.error_label.setText(str(result))
                self._update()
        self.c.create_log(self.server, well, wellbore, log, log_name, self.profile_name, done, name_well,
                          name_wellbore)
