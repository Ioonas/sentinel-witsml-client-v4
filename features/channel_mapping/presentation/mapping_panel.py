"""Panel "Mapeo de canales": perfiles que convierten códigos WITS0 en curvas de log."""
from pathlib import Path
from typing import Dict, List, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QComboBox,
    QCompleter,
    QFrame,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QMenu,
    QMessageBox,
    QFileDialog,
    QPushButton,
    QSplitter,
    QStyledItemDelegate,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from features.channel_mapping.domain.catalog import SERVICE_PROFILES, WITS0_CATALOG, describe_code, source_unit
from features.channel_mapping.domain.conversion import relation, sources_for
from features.channel_mapping.presentation.unit_dialog import UnitDialog
from features.channel_mapping.domain.mapping import index_mnemonic_for
from features.channel_mapping.domain.mapping import ChannelMapping, MappingProfile, TimeSource, profile_from_service
from features.channel_mapping.adapters.profile_files import ProfileFileError, read_profiles, write_profiles
from features.channel_mapping.domain.profile_io import plan_import
from features.channel_mapping.presentation.import_dialog import ImportDialog
from features.channel_mapping.presentation.mapping_wizard import MappingWizard
from features.wits0_ingestion.presentation.controller import Wits0Controller
from features.witsml_transmission.domain import units
from features.witsml_transmission.presentation.growing_dialogs import UnitDelegate
from ui import layout_memory
from ui.empty_state import EmptyState
from ui.icons import apply_icons, header_tips, icon
from ui.tables import in_bulk, numeric_item

COLUMNS = ["Activo", "Código", "Mnemónico", "Llega en", "Se envía en", "Offset", "Descripción"]
COL_ACTIVE, COL_CODE, COL_MNEMONIC, COL_ARRIVES, COL_SENDS, COL_OFFSET, COL_DESC = range(7)
_COLUMN_TIPS = {COL_ARRIVES: "Unidad en la que el equipo manda el dato; vacío: la misma que se envía",
                COL_SENDS: "Unidad de la curva en el servidor (diccionario WITSML)",
                COL_OFFSET: "Calibración: se suma después de convertir, en la unidad «Se envía en»"}
_FACTOR = Qt.ItemDataRole.UserRole  # factor heredado de perfiles anteriores (en la celda «Llega en»)
_RANGE = Qt.ItemDataRole.UserRole  # (mín, máx) del rango válido (en la celda «Offset»)
_MARK = Qt.ItemDataRole.UserRole + 7  # "error" en el mnemónico de una fila con errores


class _ArrivesDelegate(QStyledItemDelegate):
    """«Llega en»: solo las unidades que se pueden convertir a la de envío de la fila."""

    def createEditor(self, parent, option, index):  # noqa: N802 (API de Qt)
        combo = QComboBox(parent)
        combo.setEditable(True)
        sends = index.siblingAtColumn(COL_SENDS).data() or ""
        combo.addItems(["", *[u for u in sources_for(sends) if u != sends]])
        completer = QCompleter(combo.model(), combo)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        combo.setCompleter(completer)
        return combo

    def setEditorData(self, editor, index):  # noqa: N802
        editor.setCurrentText(index.data() or "")

    def setModelData(self, editor, model, index):  # noqa: N802
        model.setData(index, editor.currentText().strip())
_TIME_SOURCES = [
    (TimeSource.CLOCK, "Hora de recepción en este equipo"),
    (TimeSource.EPOCH_CODE, "Código WITS0 con segundos desde 1970 (UTC)"),
    (TimeSource.DATE_TIME_CODES, "Códigos de fecha (AAMMDD) y hora (HHMMSS)"),
]


def _num(text: str, default: float) -> float:
    try:
        return float(text)
    except ValueError:
        return default


def _num_text(value: float) -> str:
    """Texto que vuelve al mismo float al guardar (sin redondear a 6 cifras)."""
    return str(int(value)) if float(value).is_integer() else repr(float(value))


class TemplateDialog(QDialog):
    """Elige la plantilla de servicio y su código índice."""

    def __init__(self, parent: Optional[QWidget]) -> None:
        super().__init__(parent)
        self.setWindowTitle("Nuevo perfil desde plantilla")
        form = QFormLayout(self)
        self.service = QComboBox()
        self.service.addItems([n for n, items in SERVICE_PROFILES.items() if items])
        self.index = QComboBox()
        form.addRow("Plantilla de servicio", self.service)
        form.addRow("Canal índice", self.index)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Crear")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)
        self.service.currentTextChanged.connect(self._fill)
        self._fill(self.service.currentText())

    def _fill(self, service: str) -> None:
        self.index.clear()
        items = SERVICE_PROFILES.get(service, [])
        # Primero los candidatos naturales a índice: longitud o tiempo.
        ranked = sorted(items, key=lambda i: units.quantity(i[2]) not in ("length", "time"))
        for code, mnemonic, unit, desc in ranked:
            self.index.addItem(f"{code} · {mnemonic} ({unit or 'sin unidad'})", code)


class MappingPanel(QWidget):
    def __init__(self, controller: Wits0Controller) -> None:
        super().__init__()
        self.c = controller
        self._current: Optional[str] = None
        self._loading = False
        self._build()
        self._reload_list()
        self.c.profiles_changed.connect(self._sync_list)  # perfiles creados o importados en otro lugar

    # ---- construcción -------------------------------------------------------

        apply_icons(self, (
            ("wizard_btn", "sliders-horizontal", "Asistente · crea un perfil paso a paso con una fuente en vivo", False),
            ("from_template_btn", "", "Desde plantilla · crea un perfil con los canales WITS0 típicos", False),
            ("blank_btn", "", "En blanco · crea un perfil vacío para llenarlo a mano", False),
            ("duplicate_btn", "copy-plus", "Duplicar · copia el perfil elegido con otro nombre", True),
            ("delete_btn", "", "Eliminar · borra el perfil; pide confirmación", False),
            ("import_btn", "", "Importar · carga perfiles desde un archivo JSON", False),
            ("export_btn", "download", "Exportar · guarda el perfil elegido en un archivo JSON", True),
            ("add_channel_btn", "plus", "Agregar canal · añade una fila al mapeo", False),
            ("remove_channel_btn", "", "Quitar seleccionados · elimina del perfil los canales seleccionados", False),
            ("save_btn", "save", "Guardar perfil · guarda los cambios del perfil", False),
            ("unit_btn", "ruler", "Unidad y offset · en qué unidad llega, en cuál se envía y la calibración "
                                  "del canal elegido", False),
        ))
    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        title = QLabel("Mapeo de canales")
        title.setObjectName("Title")
        hint = QLabel("Un perfil convierte los códigos WITS0 de una fuente en las curvas de un log. "
                      "Una fuente usa un perfil y envía a un log del servidor.")
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        root.addWidget(title)
        root.addWidget(hint)

        split = QSplitter(Qt.Orientation.Horizontal)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        self.profiles_title = QLabel("Perfiles")
        self.profiles_title.setObjectName("SectionTitle")
        lv.addWidget(self.profiles_title)
        self.profiles = QListWidget()
        self.profiles.setWordWrap(True)
        self.profiles.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        lv.addWidget(self.profiles, 1)
        # Dos filas: así la lista de perfiles puede angostarse y deja espacio a la tabla de canales.
        row0, row1, row2 = QHBoxLayout(), QHBoxLayout(), QHBoxLayout()
        self.wizard_btn = QPushButton("Asistente…")
        self.wizard_btn.setObjectName("Primary")
        self.wizard_btn.setToolTip("Crea un perfil o agrega canales desde una plantilla, "
                                   "lo que llega en vivo o el catálogo WITS0.")
        row0.addWidget(self.wizard_btn, 1)
        self.from_template_btn = QPushButton("Desde plantilla…")
        self.blank_btn = QPushButton("En blanco")
        self.duplicate_btn = QPushButton("Duplicar")
        self.delete_btn = QPushButton("Eliminar")
        self.delete_btn.setObjectName("Danger")
        row1.addWidget(self.from_template_btn, 1)
        row1.addWidget(self.blank_btn, 1)
        row2.addWidget(self.duplicate_btn, 1)
        row2.addWidget(self.delete_btn, 1)
        row3 = QHBoxLayout()
        self.import_btn = QPushButton("Importar…")
        self.import_btn.setToolTip("Perfiles .json de v4, archivos .json/.csv del cliente anterior o su base "
                                   "sentinel_store.db (también trae sus conexiones como fuentes).")
        self.export_btn = QPushButton("Exportar…")
        export_menu = QMenu(self.export_btn)
        self.export_one_action = export_menu.addAction("Este perfil…", lambda: self._export(only_current=True))
        export_menu.addAction("Todos los perfiles…", lambda: self._export(only_current=False))
        self.export_btn.setMenu(export_menu)
        row3.addWidget(self.import_btn, 1)
        row3.addWidget(self.export_btn, 1)
        lv.addLayout(row0)
        lv.addLayout(row1)
        lv.addLayout(row2)
        lv.addLayout(row3)
        split.addWidget(left)

        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        self.lock_bar = QFrame()
        self.lock_bar.setObjectName("Message")
        self.lock_bar.setProperty("kind", "lock")
        lock_row = QHBoxLayout(self.lock_bar)
        lock_row.setContentsMargins(10, 6, 10, 6)
        self.lock_icon = QLabel()
        self.lock_text = QLabel()
        self.lock_text.setWordWrap(True)
        lock_row.addWidget(self.lock_icon)
        lock_row.addWidget(self.lock_text, 1)
        self.lock_bar.hide()
        rv.addWidget(self.lock_bar)
        self.form_box = QWidget()
        form = QFormLayout(self.form_box)
        form.setContentsMargins(0, 0, 0, 0)
        self.name = QLineEdit()
        self.index_kind = QComboBox()
        self.index_kind.addItems(["Profundidad", "Tiempo"])
        self.time_source = QComboBox()
        for value, label in _TIME_SOURCES:
            self.time_source.addItem(label, value)
        self.index_code = QLineEdit()
        self.index_code.setPlaceholderText("4 dígitos, p. ej. 0110")
        self.date_code = QLineEdit()
        self.date_code.setPlaceholderText("4 dígitos, p. ej. 0105")
        self.date_time_zone = QComboBox()
        self.date_time_zone.addItem("UTC (estándar WITS)", True)
        self.date_time_zone.addItem("Hora local de este equipo", False)
        self.date_time_zone.setToolTip("La especificación WITS envía fecha y hora en UTC. "
                                       "Elige hora local solo si tu equipo de campo no la sigue.")
        self.index_mnemonic = QLineEdit()
        self.index_unit = QComboBox()
        self.index_unit.setEditable(True)
        self.index_unit.addItems(units.length_units())
        form.addRow("Nombre", self.name)
        form.addRow("Índice", self.index_kind)
        form.addRow("Hora del índice", self.time_source)
        form.addRow("Código del índice", self.index_code)
        form.addRow("Código de fecha", self.date_code)
        form.addRow("Zona de fecha y hora", self.date_time_zone)
        form.addRow("Mnemónico del índice", self.index_mnemonic)
        form.addRow("Unidad del índice", self.index_unit)
        self.form = form
        rv.addWidget(self.form_box)

        head = QHBoxLayout()
        self.channels_title = QLabel("Canales")
        self.channels_title.setObjectName("SectionTitle")
        head.addWidget(self.channels_title)
        head.addStretch(1)
        self.add_channel_btn = QPushButton("Agregar canal")
        self.remove_channel_btn = QPushButton("Quitar")
        self.unit_btn = QPushButton("Unidad y offset…")
        head.addWidget(self.unit_btn)
        head.addWidget(self.add_channel_btn)
        head.addWidget(self.remove_channel_btn)
        rv.addLayout(head)
        self.channels = QTableWidget(0, len(COLUMNS))
        self.channels.setHorizontalHeaderLabels(COLUMNS)
        for col, tip in _COLUMN_TIPS.items():
            self.channels.horizontalHeaderItem(col).setToolTip(tip)
        header = self.channels.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(COL_DESC, QHeaderView.ResizeMode.Stretch)
        layout_memory.remember_header("mapeo.canales", header)  # ancho y orden de las columnas
        self.channels.verticalHeader().hide()
        self._units = UnitDelegate(self.channels)
        self.channels.setItemDelegateForColumn(COL_SENDS, self._units)
        self._arrives = _ArrivesDelegate(self.channels)
        self.channels.setItemDelegateForColumn(COL_ARRIVES, self._arrives)
        self.channels.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._edit_triggers = self.channels.editTriggers()
        rv.addWidget(self.channels, 1)
        bar = QHBoxLayout()
        self.dirty_label = QLabel("")
        self.dirty_label.setObjectName("Dirty")
        bar.addWidget(self.dirty_label)
        bar.addStretch(1)
        self.save_btn = QPushButton("Guardar perfil")
        self.save_btn.setToolTip("Guardar perfil (Ctrl+S)")
        self.save_btn.setObjectName("Primary")
        bar.addWidget(self.save_btn)
        rv.addLayout(bar)
        self.errors = QLabel()
        self.errors.setObjectName("Error")
        self.errors.setWordWrap(True)
        self.warnings = QLabel()
        self.warnings.setObjectName("Warning")
        self.warnings.setWordWrap(True)
        rv.addWidget(self.errors)
        rv.addWidget(self.warnings)
        self.empty_state = EmptyState("No hay perfiles de mapeo.", "sliders-horizontal")
        self.empty_state.setAction("Asistente…", lambda: self.wizard_btn.click(),
                                   "Crea un perfil de mapeo paso a paso")
        holder = QWidget()
        hv = QVBoxLayout(holder)
        hv.setContentsMargins(0, 0, 0, 0)
        hv.addWidget(right, 1)
        hv.addWidget(self.empty_state, 1)
        split.addWidget(holder)
        split.setSizes([220, 940])
        root.addWidget(split, 1)
        self.editor = right

        self.profiles.currentTextChanged.connect(self._on_list_changed)
        self.wizard_btn.clicked.connect(self._open_wizard)
        self.import_btn.clicked.connect(self._import)
        self.from_template_btn.clicked.connect(self._from_template)
        self.blank_btn.clicked.connect(self._blank)
        self.duplicate_btn.clicked.connect(self._duplicate)
        self.delete_btn.clicked.connect(self._delete)
        self.add_channel_btn.clicked.connect(self._add_row)
        self.remove_channel_btn.clicked.connect(self._remove_rows)
        self.save_btn.clicked.connect(self._save)
        self.unit_btn.clicked.connect(self.edit_unit)
        self.channels.itemChanged.connect(self._item_changed)
        self.channels.itemSelectionChanged.connect(self._update_lock)
        self.channels.cellDoubleClicked.connect(self._cell_double_clicked)
        self.channels.customContextMenuRequested.connect(self._channel_menu)
        self.c.running_changed.connect(lambda *_: self._update_lock())
        for w in (self.name, self.index_code, self.date_code, self.index_mnemonic):
            w.textChanged.connect(self._validate)
        self.index_unit.currentTextChanged.connect(self._validate)
        self.index_kind.currentIndexChanged.connect(self._kind_changed)
        self.time_source.currentIndexChanged.connect(self._kind_changed)
        self.date_time_zone.currentIndexChanged.connect(self._validate)

    # ---- cambios sin guardar ------------------------------------------------

    @property
    def is_dirty(self) -> bool:
        if self._current is None or self._loading:
            return False
        stored = self.c.profile(self._current)
        return stored is not None and self._read_form() != stored

    def _update_dirty(self) -> None:
        self.dirty_label.setText("• Cambios sin guardar" if self.is_dirty else "")

    def can_leave(self) -> bool:
        """Antes de cambiar de perfil o de sección: guardar, descartar o quedarse."""
        if not self.is_dirty:
            return True
        answer = QMessageBox.question(
            self, "Cambios sin guardar", f"El perfil «{self._current}» tiene cambios sin guardar.",
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save)
        if answer == QMessageBox.StandardButton.Save:
            if not self.save_btn.isEnabled():
                QMessageBox.information(self, "No se puede guardar", "Corrige los errores del perfil antes de guardar.")
                return False
            self._save()
            return True
        if answer == QMessageBox.StandardButton.Discard:
            self._select(self._current)
            return True
        return False

    def _on_list_changed(self, name: str) -> None:
        if self._loading or name == self._current:
            return
        previous = self._current
        if not self.can_leave():
            self._select_in_list(previous)  # se queda en el perfil con cambios
            return
        self._select(name)
        self._select_in_list(name)

    def show_profile(self, name: str) -> None:
        """Abre el perfil (lo usa Transmisión con «Editar en Mapeo»)."""
        self._select_in_list(name)
        self._select(name)

    def _select_in_list(self, name: Optional[str]) -> None:
        self.profiles.blockSignals(True)
        matches = self.profiles.findItems(name, Qt.MatchFlag.MatchExactly) if name else []
        if matches:
            self.profiles.setCurrentItem(matches[0])
        self.profiles.blockSignals(False)

    # ---- lista de perfiles --------------------------------------------------

    def _sync_list(self) -> None:
        """Perfiles cambiados desde otro lugar: actualiza la lista sin perder la edición en curso."""
        names = [p.name for p in self.c.profiles]
        if names == [self.profiles.item(i).text() for i in range(self.profiles.count())]:
            return
        if self._current in names:
            self.profiles.blockSignals(True)
            self.profiles.clear()
            self.profiles.addItems(names)
            self.profiles.blockSignals(False)
            self._select_in_list(self._current)
        else:
            self._reload_list()

    def _reload_list(self, select: str = "") -> None:
        self.profiles.blockSignals(True)
        self.profiles.clear()
        self.profiles.addItems([p.name for p in self.c.profiles])
        self.profiles.blockSignals(False)
        target = select or self._current
        names = [p.name for p in self.c.profiles]
        chosen = target if target in names else (names[0] if names else "")
        self._select(chosen)
        self._select_in_list(chosen)

    def _unique(self, base: str) -> str:
        name, n = base, 2
        while self.c.profile(name):
            name, n = f"{base} ({n})", n + 1
        return name

    def create_from_service(self, service: str, index_code: str) -> None:
        profile = profile_from_service(service, index_code)
        profile.name = self._unique(service)
        self.c.put_profile(profile)
        self._reload_list(profile.name)

    def create_blank(self, name: str) -> None:
        profile = MappingProfile(self._unique(name), "depth", "0110", "DMEA", "m", [])
        self.c.put_profile(profile)
        self._reload_list(profile.name)

    # ---- exportar e importar -------------------------------------------------------

    def export_to(self, path, only_current: bool) -> int:
        if only_current:
            current = self._read_form() if self._current else None
            profiles = [current] if current else []
        else:
            profiles = list(self.c.profiles)
        write_profiles(path, profiles)
        return len(profiles)

    def _export(self, only_current: bool) -> None:
        if only_current and not self._current:
            QMessageBox.information(self, "Exportar", "Selecciona un perfil para exportarlo.")
            return
        default = (self._current if only_current else "perfiles de mapeo") or "perfiles"
        safe = "".join(ch if ch.isalnum() or ch in " ._-" else "_" for ch in default)
        path, _ = QFileDialog.getSaveFileName(self, "Exportar perfiles", f"{safe}.json", "Perfiles (*.json)")
        if path:
            n = self.export_to(path, only_current)
            QMessageBox.information(self, "Exportar", f"{n} perfil{'es' if n != 1 else ''} exportado"
                                    f"{'s' if n != 1 else ''} a {Path(path).name}.")

    def _import(self) -> None:
        if not self.can_leave():
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "Importar perfiles", "",
            "Perfiles y cliente anterior (*.json *.csv *.db);;Base del cliente anterior (sentinel_store.db)")
        if path:
            self.import_path(path)

    def import_path(self, path: str) -> bool:
        """Importa perfiles de un archivo (diálogo o arrastre). False si el archivo no es de perfiles."""
        try:
            result = read_profiles(path)
        except ProfileFileError as exc:
            QMessageBox.warning(self, "No se pudo importar", str(exc))
            return False
        plan = plan_import(result, [p.name for p in self.c.profiles], [s.name for s in self.c.sources])
        dlg = ImportDialog(self, plan, existing_profiles=[p.name for p in self.c.profiles])
        if dlg.exec():
            self.apply_import(*dlg.selection())
        return True

    def apply_import(self, profiles, sources) -> None:
        self.c.import_items(list(profiles), list(sources))
        self._reload_list(profiles[0].name if profiles else "")

    def _open_wizard(self) -> Optional[str]:
        """Abre el asistente. Devuelve el nombre del perfil nuevo creado (None si se canceló o se agregó)."""
        # incluye cambios sin guardar; un perfil bloqueado solo sirve de base para uno nuevo
        current = self._read_form() if self._current and not self._locked_by() else None
        dlg = MappingWizard(self.c, current, parent=self)
        if dlg.exec():
            profile = dlg.result_profile()
            self.take_wizard_result(profile, dlg.merged)
            return None if dlg.merged else profile.name
        return None

    def take_wizard_result(self, profile: MappingProfile, merged: bool) -> None:
        """Perfil nuevo: se agrega a la lista. Agregado al abierto: queda en el editor sin guardar."""
        if not merged:
            self.c.put_profile(profile)
            self._reload_list(profile.name)
            return
        self._fill_editor(profile)
        self._validate()

    def _from_template(self) -> None:
        dlg = TemplateDialog(self)
        if dlg.exec():
            self.create_from_service(dlg.service.currentText(), dlg.index.currentData())

    def _blank(self) -> None:
        name, ok = QInputDialog.getText(self, "Perfil en blanco", "Nombre del perfil:")
        if ok and name.strip():
            self.create_blank(name.strip())

    def _duplicate(self) -> None:
        if not self._current:
            return
        copy = self._read_form()
        copy.name = self._unique(f"{self._current} copia")
        self.c.put_profile(copy)
        self._reload_list(copy.name)

    def _delete(self) -> None:
        if not self._current or self._locked_by():
            return
        users = [s.name for s in self.c.sources if s.profile_name == self._current]
        if users:
            QMessageBox.information(self, "Perfil en uso",
                                    f"Lo usan las fuentes: {', '.join(users)}. Cámbiales el perfil primero.")
            return
        if QMessageBox.question(self, "Eliminar perfil", f"¿Eliminar el perfil «{self._current}»?") \
                == QMessageBox.StandardButton.Yes:
            self.c.delete_profile(self._current)
            self._current = None
            self._reload_list()

    # ---- editor -------------------------------------------------------------

    def _select(self, name: str) -> None:
        profile = self.c.profile(name) if name else None
        self._current = profile.name if profile else None
        self.editor.setVisible(profile is not None)
        self.empty_state.setVisible(not self.c.profiles)
        self.dirty_label.setText("")
        if profile is None:
            self.channels.setRowCount(0)
            self.errors.clear()
            self.warnings.clear()
            return
        self._fill_editor(profile)

    @in_bulk("channels")
    def _fill_editor(self, profile: MappingProfile) -> None:
        self._loading = True
        self.name.setText(profile.name)
        self.index_kind.setCurrentIndex(1 if profile.is_time else 0)
        self.time_source.setCurrentIndex([v for v, _ in _TIME_SOURCES].index(profile.time_source))
        self.index_code.setText(profile.index_code)
        self.date_code.setText(profile.date_code)
        self.date_time_zone.setCurrentIndex(0 if profile.date_time_utc else 1)
        self.index_mnemonic.setText(profile.index_mnemonic)
        self.index_unit.setCurrentText(profile.index_unit)
        self.channels.setRowCount(0)
        for ch in profile.channels:
            self._append_row(ch)
        self._loading = False
        self._kind_changed()

    def _append_row(self, ch: ChannelMapping) -> None:
        r = self.channels.rowCount()
        self.channels.insertRow(r)
        active = QTableWidgetItem()
        active.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
        active.setCheckState(Qt.CheckState.Checked if ch.enabled else Qt.CheckState.Unchecked)
        self.channels.setItem(r, 0, active)
        values = [ch.code, ch.mnemonic, ch.source_unit, ch.unit, _num_text(ch.offset), ch.description]
        for c, v in enumerate(values, start=1):
            self.channels.setItem(r, c, numeric_item(v) if c == COL_OFFSET else QTableWidgetItem(v))
        self.channels.item(r, COL_ARRIVES).setData(_FACTOR, ch.factor)
        self.channels.item(r, COL_OFFSET).setData(_RANGE, (ch.valid_min, ch.valid_max))
        if ch.code:
            self.channels.item(r, COL_CODE).setToolTip(describe_code(ch.code))
        self._row_tips(r)

    def _row_tips(self, r: int) -> None:
        arrives = self.channels.item(r, COL_ARRIVES)
        if arrives is None:
            return
        src, unit = self._cell(r, COL_ARRIVES), self._cell(r, COL_SENDS)
        factor = arrives.data(_FACTOR) or 1.0
        tip = relation(src, unit) if src and src != unit else "Llega en la misma unidad que se envía."
        if factor != 1.0:
            tip += f"\nFactor heredado ×{factor:g}: quítalo en «Unidad y offset…»."
        arrives.setToolTip(tip)
        offset_item = self.channels.item(r, COL_OFFSET)
        lo, hi = (offset_item.data(_RANGE) or (None, None)) if offset_item is not None else (None, None)
        if offset_item is not None:
            rng = ("" if lo is None and hi is None else
                   f"\nRango válido: {'—' if lo is None else f'{lo:g}'} a {'—' if hi is None else f'{hi:g}'} {unit}")
            offset_item.setToolTip("Se suma después de convertir, en la unidad «Se envía en»." + rng)

    def _add_row(self) -> None:
        self._append_row(ChannelMapping("", "", ""))
        self.channels.scrollToBottom()
        self._validate()

    def _remove_rows(self) -> None:
        for r in sorted({i.row() for i in self.channels.selectedIndexes()}, reverse=True):
            self.channels.removeRow(r)
        self._validate()

    def _cell(self, r: int, c: int) -> str:
        item = self.channels.item(r, c)
        return item.text().strip() if item else ""

    def _item_changed(self, item: QTableWidgetItem) -> None:
        if self._loading:
            return
        if item.column() == 1:
            # Al escribir un código conocido se completan mnemónico, unidad y descripción vacíos.
            self._loading = True
            item.setToolTip(describe_code(item.text().strip()) if item.text().strip() else "")
            self._loading = False
            code = item.text().strip()
            known = WITS0_CATALOG.get(code)
            if known:
                self._loading = True
                arrives = source_unit(code)
                for col, value in ((COL_MNEMONIC, known[0]), (COL_SENDS, known[1]), (COL_DESC, known[2]),
                                   (COL_ARRIVES, arrives if arrives != known[1] else "")):
                    if not self._cell(item.row(), col):
                        self.channels.setItem(item.row(), col, QTableWidgetItem(value))
                self._loading = False
        if item.column() in (COL_ARRIVES, COL_SENDS):
            self._loading = True
            self._row_tips(item.row())
            self._loading = False
        self._validate()

    def _kind_changed(self) -> None:
        is_time = self.index_kind.currentIndex() == 1
        if self.sender() is self.index_kind and not getattr(self, "_loading", False):
            self.index_mnemonic.setText(index_mnemonic_for("time" if is_time else "depth",
                                                           self.index_mnemonic.text()))
        source = self.time_source.currentData()
        self.form.setRowVisible(self.time_source, is_time)
        self.form.setRowVisible(self.index_code, not is_time or source != TimeSource.CLOCK)
        self.form.setRowVisible(self.date_code, is_time and source == TimeSource.DATE_TIME_CODES)
        self.form.setRowVisible(self.date_time_zone, is_time and source == TimeSource.DATE_TIME_CODES)
        self.form.setRowVisible(self.index_unit, not is_time)
        self._validate()

    def _read_form(self) -> MappingProfile:
        is_time = self.index_kind.currentIndex() == 1
        channels: List[ChannelMapping] = []
        for r in range(self.channels.rowCount()):
            active = self.channels.item(r, 0)
            unit, src = self._cell(r, COL_SENDS), self._cell(r, COL_ARRIVES)
            arrives = self.channels.item(r, COL_ARRIVES)
            offset_item = self.channels.item(r, COL_OFFSET)
            lo, hi = (offset_item.data(_RANGE) if offset_item is not None and offset_item.data(_RANGE) else (None, None))
            channels.append(ChannelMapping(
                code=self._cell(r, COL_CODE), mnemonic=self._cell(r, COL_MNEMONIC), unit=unit,
                factor=float(arrives.data(_FACTOR) or 1.0) if arrives else 1.0,
                offset=_num(self._cell(r, COL_OFFSET), 0.0),
                enabled=bool(active) and active.checkState() == Qt.CheckState.Checked,
                description=self._cell(r, COL_DESC), source_unit=src if src != unit else "",
                valid_min=lo, valid_max=hi))
        return MappingProfile(
            name=self.name.text().strip(), index_kind="time" if is_time else "depth",
            index_code=self.index_code.text().strip(), index_mnemonic=self.index_mnemonic.text().strip(),
            index_unit="" if is_time else self.index_unit.currentText().strip(), channels=channels,
            time_source=self.time_source.currentData() if is_time else TimeSource.CLOCK,
            date_code=self.date_code.text().strip(),
            date_time_utc=bool(self.date_time_zone.currentData()))

    def _number_errors(self) -> List[str]:
        out = []
        for r in range(self.channels.rowCount()):
            text = self._cell(r, COL_OFFSET)
            try:
                float(text or "0")
            except ValueError:
                out.append(f"Fila {r + 1}: el offset «{text}» no es numérico.")
        return out

    def _validate(self) -> None:
        if self._loading or self._current is None:
            return
        profile = self._read_form()
        errors = self._number_errors() + profile.errors()
        if profile.name != self._current and self.c.profile(profile.name):
            errors.insert(0, f"Ya existe un perfil llamado «{profile.name}».")
        self.errors.setText("\n".join(f"• {e}" for e in errors[:8]))
        self.errors.setVisible(bool(errors))
        self._mark_rows(errors)
        warnings = profile.warnings()
        self.warnings.setText("\n".join(f"• {w}" for w in warnings[:4]))
        self.warnings.setVisible(bool(warnings))
        self._has_errors = bool(errors)
        self._update_dirty()
        self._update_lock()

    @in_bulk("channels")
    def _mark_rows(self, errors: List[str]) -> None:
        """La fila de cada error «Canal X: …» se marca en la tabla, con el error en su tooltip."""
        by_mnemonic: Dict[str, List[str]] = {}
        for e in errors:
            if e.startswith("Canal ") and ":" in e:
                by_mnemonic.setdefault(e[6:e.index(":")].strip(), []).append(e)
        from PySide6.QtWidgets import QApplication
        from ui.styles.tokens import palette_named
        danger = QColor(palette_named(QApplication.instance().property("theme_name") or "dark").danger_text)
        loading, self._loading = self._loading, True
        for r in range(self.channels.rowCount()):
            item = self.channels.item(r, COL_MNEMONIC)
            if item is None:
                continue
            found = by_mnemonic.get(item.text().strip())
            item.setData(_MARK, "error" if found else None)
            item.setToolTip("\n".join(found) if found else "")
            item.setForeground(QBrush(danger) if found and danger is not None else QBrush())
        self._loading = loading

    def _save(self) -> None:
        if self._locked_by():
            return
        profile = self._read_form()
        old = self._current or profile.name
        for s in self.c.sources:  # las fuentes siguen al perfil si se renombra
            if s.profile_name == old and old != profile.name:
                s.profile_name = profile.name
        self.c.put_profile(profile, previous_name=old)
        self.c.save_profile_by_name(profile.name)
        self._current = profile.name
        self._reload_list(profile.name)

    # ---- unidad y offset ----------------------------------------------------

    def _cell_double_clicked(self, row: int, col: int) -> None:
        if col in (COL_ARRIVES, COL_SENDS, COL_OFFSET) and not self._locked_by():
            self.channels.selectRow(row)
            self.edit_unit()

    def _channel_menu(self, pos) -> None:
        if self.channels.itemAt(pos) is None or self._locked_by():
            return
        self.channels.selectRow(self.channels.itemAt(pos).row())
        menu = QMenu(self)
        menu.addAction("Unidad y offset…", self.edit_unit)
        menu.addAction("Quitar offset", self._clear_offset)
        menu.exec(self.channels.viewport().mapToGlobal(pos))

    def _selected_row(self) -> Optional[int]:
        rows = {i.row() for i in self.channels.selectedIndexes()}
        return next(iter(rows)) if len(rows) == 1 else None

    def _live_for(self, code: str):
        """(valor actual, fuente) de una fuente que use este perfil, si llegó en la última trama."""
        sources = sorted(self.c.sources, key=lambda s: s.profile_name != self._current)  # primero las del perfil
        for s in sources:
            physical = s.physical(code) if s.profile_name == self._current else code
            value = self.c.last_frame(s.name).get(physical)
            if value is not None:
                return value, s.name
        for name in getattr(self.c, "_last_frames", {}):  # fuentes que reciben sin estar configuradas aquí
            value = self.c.last_frame(name).get(code)
            if value is not None:
                return value, name
        return None, ""

    def unit_dialog(self, row: int) -> UnitDialog:
        ch = self._read_form().channels[row]
        live, source = self._live_for(ch.code)
        return UnitDialog(self, ch, live=live, live_source=source)

    def edit_unit(self) -> None:
        row = self._selected_row()
        if row is None or self._locked_by():
            return
        dlg = self.unit_dialog(row)
        if dlg.exec():
            self.set_row_channel(row, dlg.channel())

    def set_row_channel(self, row: int, ch: ChannelMapping) -> None:
        self._loading = True
        for col, value in ((COL_ARRIVES, ch.source_unit), (COL_SENDS, ch.unit), (COL_OFFSET, _num_text(ch.offset))):
            self.channels.item(row, col).setText(value)
        self.channels.item(row, COL_ARRIVES).setData(_FACTOR, ch.factor)
        self.channels.item(row, COL_OFFSET).setData(_RANGE, (ch.valid_min, ch.valid_max))
        self._row_tips(row)
        self._loading = False
        self._validate()

    def _clear_offset(self) -> None:
        row = self._selected_row()
        if row is not None:
            self.channels.item(row, COL_OFFSET).setText("0")

    # ---- bloqueo durante la transmisión ---------------------------------------

    def _locked_by(self) -> List[str]:
        return self.c.profile_locked_by(self._current) if self._current else []

    def _update_lock(self) -> None:
        users = self._locked_by()
        locked = bool(users)
        if locked:
            self.lock_text.setText(f"«{self._current}» se usa en {', '.join(users)}, que está recibiendo. "
                                   "Detén la transmisión para cambiarlo; mientras tanto puedes duplicarlo.")
            self.lock_icon.setPixmap(icon("lock").pixmap(16, 16))
        self.lock_bar.setVisible(locked)
        self.form_box.setEnabled(not locked)
        self.channels.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers if locked else self._edit_triggers)
        for b in (self.add_channel_btn, self.remove_channel_btn, self.delete_btn):
            b.setEnabled(not locked and self._current is not None)
        self.unit_btn.setEnabled(not locked and self._selected_row() is not None)
        self.save_btn.setEnabled(not locked and not getattr(self, "_has_errors", False))
        flags = Qt.ItemFlag.ItemIsSelectable | (
            Qt.ItemFlag.NoItemFlags if locked else Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
        loading, self._loading = self._loading, True  # cambiar banderas emite itemChanged
        for r in range(self.channels.rowCount()):
            active = self.channels.item(r, COL_ACTIVE)
            if active is not None and active.flags() != flags:
                active.setFlags(flags)
        self._loading = loading
