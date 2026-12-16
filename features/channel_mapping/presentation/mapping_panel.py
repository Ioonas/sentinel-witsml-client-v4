"""Panel "Mapeo de canales": perfiles que convierten códigos WITS0 en curvas de log."""
from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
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
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from features.channel_mapping.domain.catalog import SERVICE_PROFILES, WITS0_CATALOG, describe_code
from features.channel_mapping.domain.mapping import ChannelMapping, MappingProfile, TimeSource, profile_from_service
from features.channel_mapping.adapters.profile_files import ProfileFileError, read_profiles, write_profiles
from features.channel_mapping.domain.profile_io import plan_import
from features.channel_mapping.presentation.import_dialog import ImportDialog
from features.channel_mapping.presentation.mapping_wizard import MappingWizard
from features.wits0_ingestion.presentation.controller import Wits0Controller
from features.witsml_transmission.domain import units
from features.witsml_transmission.presentation.growing_dialogs import UnitDelegate
from ui.icons import apply_icons, header_tips

COLUMNS = ["Activo", "Código", "Mnemónico", "Unidad", "Factor", "Despl.", "Descripción"]
_COLUMN_TIPS = {4: "Valor enviado = valor recibido × factor + desplazamiento",
                5: "Desplazamiento: se suma después de aplicar el factor"}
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
        form = QFormLayout()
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
        rv.addLayout(form)

        head = QHBoxLayout()
        self.channels_title = QLabel("Canales")
        self.channels_title.setObjectName("SectionTitle")
        head.addWidget(self.channels_title)
        head.addStretch(1)
        self.add_channel_btn = QPushButton("Agregar canal")
        self.remove_channel_btn = QPushButton("Quitar seleccionados")
        head.addWidget(self.add_channel_btn)
        head.addWidget(self.remove_channel_btn)
        rv.addLayout(head)
        self.channels = QTableWidget(0, len(COLUMNS))
        self.channels.setHorizontalHeaderLabels(COLUMNS)
        for col, tip in _COLUMN_TIPS.items():
            self.channels.horizontalHeaderItem(col).setToolTip(tip)
        header = self.channels.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(6, QHeaderView.ResizeMode.Stretch)
        self.channels.verticalHeader().hide()
        self._units = UnitDelegate(self.channels)
        self.channels.setItemDelegateForColumn(3, self._units)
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
        self.empty_state = QLabel("Aún no hay perfiles de mapeo.\nUsa el «Asistente…» para armar uno desde una plantilla, "
                                  "lo que llega en vivo de una fuente o el catálogo WITS0.")
        self.empty_state.setObjectName("EmptyState")
        self.empty_state.setWordWrap(True)
        self.empty_state.setAlignment(Qt.AlignmentFlag.AlignCenter)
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
        self.channels.itemChanged.connect(self._item_changed)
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
        if not path:
            return
        try:
            result = read_profiles(path)
        except ProfileFileError as exc:
            QMessageBox.warning(self, "No se pudo importar", str(exc))
            return
        plan = plan_import(result, [p.name for p in self.c.profiles], [s.name for s in self.c.sources])
        dlg = ImportDialog(self, plan, existing_profiles=[p.name for p in self.c.profiles])
        if dlg.exec():
            self.apply_import(*dlg.selection())

    def apply_import(self, profiles, sources) -> None:
        self.c.import_items(list(profiles), list(sources))
        self._reload_list(profiles[0].name if profiles else "")

    def _open_wizard(self) -> None:
        current = self._read_form() if self._current else None  # incluye cambios sin guardar
        dlg = MappingWizard(self.c, current, parent=self)
        if dlg.exec():
            self.take_wizard_result(dlg.result_profile(), dlg.merged)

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
        if not self._current:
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
        values = [ch.code, ch.mnemonic, ch.unit, _num_text(ch.factor), _num_text(ch.offset), ch.description]
        for c, v in enumerate(values, start=1):
            self.channels.setItem(r, c, QTableWidgetItem(v))
        if ch.code:
            self.channels.item(r, 1).setToolTip(describe_code(ch.code))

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
            known = WITS0_CATALOG.get(item.text().strip())
            if known:
                self._loading = True
                for col, value in ((2, known[0]), (3, known[1]), (6, known[2])):
                    if not self._cell(item.row(), col):
                        self.channels.setItem(item.row(), col, QTableWidgetItem(value))
                self._loading = False
        self._validate()

    def _kind_changed(self) -> None:
        is_time = self.index_kind.currentIndex() == 1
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
            channels.append(ChannelMapping(
                code=self._cell(r, 1), mnemonic=self._cell(r, 2), unit=self._cell(r, 3),
                factor=_num(self._cell(r, 4), 1.0), offset=_num(self._cell(r, 5), 0.0),
                enabled=bool(active) and active.checkState() == Qt.CheckState.Checked,
                description=self._cell(r, 6)))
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
            for col, label in ((4, "factor"), (5, "desplazamiento")):
                text = self._cell(r, col)
                try:
                    float(text or "0")
                except ValueError:
                    out.append(f"Fila {r + 1}: el {label} «{text}» no es numérico.")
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
        warnings = profile.warnings()
        self.warnings.setText("\n".join(f"• {w}" for w in warnings[:4]))
        self.warnings.setVisible(bool(warnings))
        self.save_btn.setEnabled(not errors)
        self._update_dirty()

    def _save(self) -> None:
        profile = self._read_form()
        old = self._current or profile.name
        for s in self.c.sources:  # las fuentes siguen al perfil si se renombra
            if s.profile_name == old and old != profile.name:
                s.profile_name = profile.name
        self.c.put_profile(profile, previous_name=old)
        self.c.save_profile_by_name(profile.name)
        self._current = profile.name
        self._reload_list(profile.name)
