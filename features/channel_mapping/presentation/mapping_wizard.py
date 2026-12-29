"""
Asistente de mapeo: Origen → Canales → Revisión.

Arma un perfil nuevo o agrega canales al perfil abierto a partir de una plantilla de
servicio, de lo que llega en vivo de una fuente o del catálogo WITS0. Las reglas son
las del dominio (`wizard.py` y `MappingProfile`), las mismas que usa el panel de Mapeo.
"""
from typing import List, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QComboBox, QCompleter, QDialog, QFormLayout, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton, QRadioButton, QStackedWidget,
    QStyledItemDelegate, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from features.channel_mapping.domain.catalog import SERVICE_PROFILES, describe_code
from features.channel_mapping.domain.conversion import targets
from features.channel_mapping.domain.mapping import index_mnemonic_for, parse_offset
from features.channel_mapping.domain.mapping import TIME_SOURCE_CHOICES, MappingProfile, TimeSource, index_visibility
from features.channel_mapping.domain.wizard import (
    ERROR, INDEX, OFF, OK, WARN, Candidate, apply, from_catalog, from_live, from_template, mark_mapped, preview,
    status, suggest_index,
)
from features.witsml_transmission.domain import units
from shared.licensing import AllowAllGate, LicenseGate, Module, requirement_hint
from ui.styles.tokens import palette_named
from ui.tables import in_bulk

COLUMNS = ["", "Código", "Mnemónico", "Llega en", "Se envía en", "Offset", "En vivo",
           "Se enviará", "Estado"]
COL_SEL, COL_CODE, COL_MNEMONIC, COL_SOURCE, COL_UNIT, COL_CAL, COL_LIVE, COL_SEND, COL_STATUS = range(9)
_STATUS_TEXT = {INDEX: "Índice", OFF: "—", OK: "✓ Correcto", WARN: "⚠ Revisar", ERROR: "✗ Error"}
_STEPS = ["1  Origen", "2  Canales", "3  Revisión"]


class _TargetUnitDelegate(QStyledItemDelegate):
    """Unidad destino: solo las convertibles desde la unidad de origen de la fila."""

    def __init__(self, wizard: "MappingWizard") -> None:
        super().__init__(wizard.table)
        self._w = wizard

    def createEditor(self, parent, option, index):  # noqa: N802
        cand = self._w.candidate_at(index.row())
        combo = QComboBox(parent)
        combo.setEditable(True)
        combo.addItems(targets(cand.source_unit) if cand.source_unit else ["", *units.all_units()])
        completer = QCompleter(combo.model(), combo)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        combo.setCompleter(completer)
        return combo

    def setEditorData(self, editor, index):  # noqa: N802
        editor.setCurrentText(index.data() or "")

    def setModelData(self, editor, model, index):  # noqa: N802
        model.setData(index, editor.currentText().strip())


class MappingWizard(QDialog):
    def __init__(self, controller, current: Optional[MappingProfile], gate: Optional[LicenseGate] = None,
                 parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.c = controller
        self.current = current
        self.gate = gate or getattr(controller, "gate", None) or AllowAllGate()
        self.cands: List[Candidate] = []
        self._loaded_key = None
        self._filling = False
        self._result: Optional[MappingProfile] = None
        self.merged = False
        self.setWindowTitle("Asistente de mapeo")
        self.resize(1080, 700)
        self._build()
        self._go(0)

    # ---- construcción -------------------------------------------------------

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        title = QLabel("Asistente de mapeo")
        title.setObjectName("Title")
        root.addWidget(title)
        chips = QHBoxLayout()
        self.chips = []
        for text in _STEPS:
            chip = QLabel(text)
            chip.setObjectName("StepChip")
            chips.addWidget(chip)
            self.chips.append(chip)
        chips.addStretch(1)
        root.addLayout(chips)
        self.stack = QStackedWidget()
        self.stack.addWidget(self._page_origin())
        self.stack.addWidget(self._page_channels())
        self.stack.addWidget(self._page_review())
        root.addWidget(self.stack, 1)
        nav = QHBoxLayout()
        self.cancel_btn = QPushButton("Cancelar")
        self.back_btn = QPushButton("Atrás")
        self.next_btn = QPushButton("Siguiente")
        self.next_btn.setObjectName("Primary")
        self.apply_btn = QPushButton("Aplicar")
        self.apply_btn.setObjectName("Primary")
        nav.addWidget(self.cancel_btn)
        nav.addStretch(1)
        nav.addWidget(self.back_btn)
        nav.addWidget(self.next_btn)
        nav.addWidget(self.apply_btn)
        root.addLayout(nav)
        self.cancel_btn.clicked.connect(self.reject)
        self.back_btn.clicked.connect(lambda: self._go(self.stack.currentIndex() - 1))
        self.next_btn.clicked.connect(lambda: self._go(self.stack.currentIndex() + 1))
        self.apply_btn.clicked.connect(self._apply)

    def _page_origin(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 8, 0, 0)
        t1 = QLabel("¿Qué quieres hacer?")
        t1.setObjectName("SectionTitle")
        v.addWidget(t1)
        self.new_radio = QRadioButton("Crear un perfil nuevo")
        self.add_radio = QRadioButton(f"Agregar canales al perfil abierto «{self.current.name}»"
                                      if self.current else "Agregar canales al perfil abierto")
        self.add_radio.setEnabled(self.current is not None)
        if self.current is None:
            self.add_radio.setToolTip("Abre un perfil en el panel de Mapeo para agregarle canales.")
        self.new_radio.setChecked(True)
        self._mode = QButtonGroup(self)
        self._mode.addButton(self.new_radio)
        self._mode.addButton(self.add_radio)
        name_row = QFormLayout()
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("Si lo dejas vacío, toma el nombre de la plantilla o de la fuente")
        name_row.addRow("Nombre del perfil", self.name_edit)
        v.addWidget(self.new_radio)
        v.addLayout(name_row)
        v.addWidget(self.add_radio)
        v.addSpacing(16)
        t2 = QLabel("¿De dónde salen los canales?")
        t2.setObjectName("SectionTitle")
        v.addWidget(t2)
        grid = QFormLayout()
        self.src_template = QRadioButton("Plantilla de servicio")
        self.template_combo = QComboBox()
        self.template_combo.addItems([n for n, items in SERVICE_PROFILES.items() if items])
        self.src_live = QRadioButton("Lo que está llegando de una fuente")
        self.live_combo = QComboBox()
        self._refresh_live()
        names = self.c.frame_sources()
        if hasattr(self.c, "frame"):  # una fuente que empieza a recibir con el asistente abierto aparece sola
            self.c.frame.connect(self._on_frame)  # método del diálogo: se desconecta solo al cerrarlo
        self.src_catalog = QRadioButton("Catálogo WITS0 completo (eliges tú los canales)")
        self._refresh_live()  # ya existe src_live: aplica habilitado y explicación
        self._source = QButtonGroup(self)
        for b in (self.src_template, self.src_live, self.src_catalog):
            self._source.addButton(b)
        (self.src_live if names else self.src_template).setChecked(True)
        grid.addRow(self.src_template, self.template_combo)
        grid.addRow(self.src_live, self.live_combo)
        grid.addRow(self.src_catalog)
        v.addLayout(grid)
        v.addStretch(1)
        self.add_radio.toggled.connect(lambda on: self.name_edit.setEnabled(not on))
        self.template_combo.activated.connect(lambda _: self.src_template.setChecked(True))
        self.live_combo.activated.connect(lambda _: self.src_live.setChecked(True))
        return page

    def _page_channels(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 8, 0, 0)
        t = QLabel("Índice del log")
        t.setObjectName("SectionTitle")
        v.addWidget(t)
        idx = QHBoxLayout()
        self.index_kind = QComboBox()
        self.index_kind.addItems(["Profundidad", "Tiempo"])
        self.time_source = QComboBox()
        for value, label in TIME_SOURCE_CHOICES:
            self.time_source.addItem(label, value)
        self.index_code = QLineEdit()
        self.index_code.setPlaceholderText("Código")
        self.index_code.setMaximumWidth(80)
        self.date_code_edit = QLineEdit()  # solo con códigos de fecha (AAMMDD o 4 dígitos según WITS0)
        self.date_code_edit.setPlaceholderText("Fecha, p. ej. 0105")
        self.date_code_edit.setMaximumWidth(100)
        self.index_mnemonic = QLineEdit()
        self.index_mnemonic.setPlaceholderText("Mnemónico")
        self.index_mnemonic.setMaximumWidth(120)
        self.index_unit = QComboBox()
        self.index_unit.setEditable(True)
        self.index_unit.addItems(units.length_units())
        self.index_labels = []
        for label, w in (("Tipo", self.index_kind), (None, self.time_source), ("Código", self.index_code),
                         ("Código de fecha", self.date_code_edit),
                         ("Mnemónico", self.index_mnemonic), ("Unidad", self.index_unit)):
            if label:
                lab = QLabel(label)
                lab.setObjectName("Muted")
                lab.setBuddy(w)
                self.index_labels.append(lab)
                idx.addWidget(lab)
                w.setProperty("label", lab)
            idx.addWidget(w)
            idx.addSpacing(8)
        idx.addStretch(1)
        v.addLayout(idx)
        tools = QHBoxLayout()
        t2 = QLabel("Canales")
        t2.setObjectName("SectionTitle")
        tools.addWidget(t2)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar código, mnemónico o descripción")
        self.search.setClearButtonEnabled(True)
        self.hide_mapped = QCheckBox("Ocultar ya mapeados")
        self.select_all = QPushButton("Seleccionar todos")
        self.select_none = QPushButton("Ninguno")
        self.counter = QLabel()
        self.counter.setObjectName("Muted")
        tools.addWidget(self.search, 1)
        tools.addWidget(self.hide_mapped)
        tools.addWidget(self.select_all)
        tools.addWidget(self.select_none)
        v.addLayout(tools)
        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(COL_STATUS, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeaderItem(COL_CAL).setToolTip(
            "Offset de calibración: se suma después de convertir, en la unidad «Se envía en».")
        self.table.horizontalHeaderItem(COL_SEND).setToolTip("Valor en vivo ya convertido a la unidad destino.")
        self.table.setItemDelegateForColumn(COL_UNIT, _TargetUnitDelegate(self))
        v.addWidget(self.table, 1)
        v.addWidget(self.counter)
        self.problems = QLabel()  # cuenta en vivo; el detalle está en el paso de revisión
        self.problems.setObjectName("Muted")
        v.addWidget(self.problems)
        self.table.itemChanged.connect(self._item_changed)
        self.search.textChanged.connect(self._filter)
        self.hide_mapped.toggled.connect(self._filter)
        self.select_all.clicked.connect(lambda: self._select_visible(True))
        self.select_none.clicked.connect(lambda: self._select_visible(False))
        for w in (self.index_code, self.index_mnemonic):
            w.textChanged.connect(self._refresh_status)
        self.index_unit.currentTextChanged.connect(self._refresh_status)
        self.index_kind.currentIndexChanged.connect(self._kind_changed)
        self.time_source.currentIndexChanged.connect(self._kind_changed)
        return page

    def _page_review(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 8, 0, 0)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        v.addWidget(self.summary)
        t = QLabel("Hallazgos")
        t.setObjectName("SectionTitle")
        v.addWidget(t)
        self.issues = QListWidget()
        self.issues.setWordWrap(True)
        self.issues.setSpacing(3)
        self.issues.setToolTip("Doble clic o Enter para ir a la fila del canal.")
        v.addWidget(self.issues, 1)
        self.issues.itemActivated.connect(self._goto_issue)
        return page

    # ---- navegación ---------------------------------------------------------

    def _go(self, step: int) -> None:
        if step == 1 and self.stack.currentIndex() == 0:
            self._load_candidates()
        if step == 2:
            self._fill_review()
        self.stack.setCurrentIndex(step)
        for i, chip in enumerate(self.chips):
            chip.setProperty("state", "current" if i == step else "done" if i < step else "todo")
            chip.style().unpolish(chip)
            chip.style().polish(chip)
        self.back_btn.setEnabled(step > 0)
        self.next_btn.setHidden(step == 2)
        self.next_btn.setText("Revisar" if step == 1 else "Siguiente")
        self.apply_btn.setHidden(step != 2)

    def _source_key(self):
        if self.src_template.isChecked():
            return ("template", self.template_combo.currentText())
        if self.src_live.isChecked():
            return ("live", self.live_combo.currentText())
        return ("catalog", "")

    def _load_candidates(self) -> None:
        key = (*self._source_key(), self.add_radio.isChecked())
        if key == self._loaded_key:
            return
        self._loaded_key = key
        kind, name, merging = key
        if kind == "template":
            self.cands = from_template(name)
        elif kind == "live":
            self.cands = from_live(self.c.last_frame(name))
        else:
            self.cands = from_catalog()
        if not self.name_edit.text().strip() and kind != "catalog":
            self.name_edit.setText(name)
        self._filling = True
        self._lock_index(merging)  # al agregar canales, el índice es el del perfil abierto y no se edita
        if merging:
            mark_mapped(self.cands, self.current)
            self._set_index(self.current)
        else:
            idx = suggest_index(self.cands)
            if idx is not None:
                is_time = units.quantity(idx.unit) == "time" or idx.mnemonic.upper().startswith("TIME")
                self.index_kind.setCurrentIndex(1 if is_time else 0)
                self.time_source.setCurrentIndex(1 if is_time else 0)
                self.index_code.setText(idx.code)
                self.index_mnemonic.setText(idx.mnemonic)
                if not is_time:
                    self.index_unit.setCurrentText(idx.unit)
        self._filling = False
        self.hide_mapped.setChecked(merging)
        self._fill_table()
        self._kind_changed()

    def _lock_index(self, locked: bool) -> None:
        for w in (self.index_kind, self.time_source, self.index_code, self.date_code_edit,
                  self.index_mnemonic, self.index_unit):
            w.setEnabled(not locked)

    def _set_index(self, p: MappingProfile) -> None:
        self.index_kind.setCurrentIndex(1 if p.is_time else 0)
        self.time_source.setCurrentIndex([v for v, _ in TIME_SOURCE_CHOICES].index(p.time_source))
        self.index_code.setText(p.index_code)
        self.index_mnemonic.setText(p.index_mnemonic)
        self.index_unit.setCurrentText(p.index_unit)
        self.date_code_edit.setText(p.date_code)
        self._date_utc = p.date_time_utc

    def _kind_changed(self) -> None:
        is_time = self.index_kind.currentIndex() == 1
        if self.sender() is self.index_kind and not getattr(self, "_loading", False):
            self.index_mnemonic.setText(index_mnemonic_for("time" if is_time else "depth",
                                                           self.index_mnemonic.text()))
        self.time_source.setVisible(is_time)
        vis = index_visibility(is_time, self.time_source.currentData())
        for w, shown in ((self.index_code, vis["index_code"]), (self.date_code_edit, vis["date_code"]),
                         (self.index_unit, vis["unit"])):
            w.setVisible(shown)
            w.property("label").setVisible(shown)
        self._refresh_status()

    # ---- tabla ----------------------------------------------------------------

    def candidate_at(self, row: int) -> Candidate:
        return self.cands[row]

    @in_bulk("table")
    def _fill_table(self) -> None:
        self._filling = True
        self.table.setRowCount(len(self.cands))
        unit_locked = not self.gate.allows(Module.UOM_CONVERSION)
        for r, c in enumerate(self.cands):
            sel = QTableWidgetItem()
            sel.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            sel.setCheckState(Qt.CheckState.Checked if c.selected else Qt.CheckState.Unchecked)
            self.table.setItem(r, COL_SEL, sel)
            for col, text, editable in ((COL_CODE, c.code, False), (COL_MNEMONIC, c.mnemonic, True),
                                        (COL_SOURCE, c.source_unit, False), (COL_UNIT, c.unit, True),
                                        (COL_CAL, format(c.calibration, "g"), True),
                                        (COL_LIVE, c.live if c.live is not None else "—", False),
                                        (COL_SEND, "", False), (COL_STATUS, "", False)):
                item = QTableWidgetItem(text)
                flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
                if editable and not (col == COL_UNIT and unit_locked and c.source_unit):
                    flags |= Qt.ItemFlag.ItemIsEditable
                item.setFlags(flags)
                self.table.setItem(r, col, item)
            self.table.item(r, COL_CODE).setToolTip(describe_code(c.code))
            if unit_locked and c.source_unit:
                self.table.item(r, COL_UNIT).setToolTip(requirement_hint(Module.UOM_CONVERSION))
        self._filling = False
        self._filter()
        self._refresh_status()

    def _item_changed(self, item: QTableWidgetItem) -> None:
        if self._filling:
            return
        c = self.cands[item.row()]
        col = item.column()
        if col == COL_SEL:
            c.selected = item.checkState() == Qt.CheckState.Checked
        elif col == COL_MNEMONIC:
            c.mnemonic = item.text().strip()
        elif col == COL_UNIT:
            c.unit = item.text().strip()
        elif col == COL_CAL:
            value = parse_offset(item.text())
            if value is None:  # se marca la fila; el valor anterior no se sustituye en silencio por 0
                c.calibration_error = f"El offset «{item.text().strip()}» no es numérico."
            else:
                c.calibration, c.calibration_error = value, ""
        self._refresh_status()

    def _filter(self) -> None:
        needle = self.search.text().strip().lower()
        hide_mapped = self.hide_mapped.isChecked()
        for r, c in enumerate(self.cands):
            text = f"{c.code} {c.mnemonic} {c.description}".lower()
            self.table.setRowHidden(r, bool(needle and needle not in text) or (hide_mapped and c.mapped))

    def _select_visible(self, on: bool) -> None:
        # Una sola pasada sin recalcular cada fila: marcar cada casilla disparaba un recálculo completo.
        self._filling = True
        try:
            for r in range(self.table.rowCount()):
                if not self.table.isRowHidden(r) and not self.cands[r].mapped:
                    self.cands[r].selected = on
                    self.table.item(r, COL_SEL).setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
        finally:
            self._filling = False
        self._refresh_status()

    def index_profile(self) -> MappingProfile:
        is_time = self.index_kind.currentIndex() == 1
        name = self.current.name if self.add_radio.isChecked() else self.name_edit.text().strip()
        return MappingProfile(
            name=name, index_kind="time" if is_time else "depth", index_code=self.index_code.text().strip(),
            index_mnemonic=self.index_mnemonic.text().strip(),
            index_unit="" if is_time else self.index_unit.currentText().strip(),
            time_source=self.time_source.currentData() if is_time else TimeSource.CLOCK,
            date_code=self.date_code_edit.text().strip(), date_time_utc=getattr(self, "_date_utc", True))

    @in_bulk("table")
    def _refresh_status(self) -> None:
        if self._filling or not self.cands:
            return
        p = palette_named(QApplication.instance().property("theme_name") or "dark")
        colors = {OK: p.success_text, WARN: p.warning_text, ERROR: p.danger_text}
        index = self.index_profile()
        self._filling = True
        for r, c in enumerate(self.cands):
            level, why = status(c, self.cands, index, self.gate)
            item = self.table.item(r, COL_STATUS)
            item.setText(f"{_STATUS_TEXT[level]}  {why}".strip() if level in (OK, WARN, ERROR) else _STATUS_TEXT[level])
            item.setToolTip(why)
            if level in colors:
                item.setForeground(QColor(colors[level]))
            sel = self.table.item(r, COL_SEL)
            checkable = Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
            sel.setFlags(Qt.ItemFlag.ItemIsSelectable if level == INDEX else checkable)
            if level == INDEX:
                sel.setData(Qt.ItemDataRole.CheckStateRole, None)
            elif sel.data(Qt.ItemDataRole.CheckStateRole) is None:
                sel.setCheckState(Qt.CheckState.Checked if c.selected else Qt.CheckState.Unchecked)
            shown = preview(c)
            if shown != "—" and c.source_unit and c.unit and c.source_unit != c.unit:
                # Vista previa con 6 decimales como máximo; el envío usa la precisión completa.
                shown = f"{float(shown):.6f}".rstrip("0").rstrip(".")
            self.table.item(r, COL_SEND).setText(shown if c.selected and level != INDEX else "")
        self._filling = False
        chosen = sum(1 for c in self.cands if c.selected and c.code != index.index_code)
        self.counter.setText(f"{chosen} de {len(self.cands)} canales seleccionados")
        _, rows = self._issues()
        n = len(rows)
        self.problems.setText("Sin problemas por ahora." if n == 0 else
                              f"{n} problema{'s' if n != 1 else ''} por resolver; se revisan en el paso siguiente.")

    # ---- revisión -------------------------------------------------------------

    def _issues(self):
        index = self.index_profile()
        rows = []
        for r, c in enumerate(self.cands):
            level, why = status(c, self.cands, index, self.gate)
            if level in (ERROR, WARN):
                rows.append((level, f"{c.code} {c.mnemonic}".strip() + f": {why}", r))
        result = apply(self.cands, index, self.current if self.add_radio.isChecked() else None)
        flagged = {c.mnemonic.strip() for _, _, row in rows if row is not None
                   for c in [self.cands[row]]}
        for e in result.errors(self.gate):
            # Un error de perfil se omite solo si ya aparece como hallazgo de su misma fila; el resto se muestra,
            # incluidos los conflictos con los canales del perfil abierto.
            if any(e.startswith(f"Canal {m}:") or e.startswith(f"Mnemónico «{m}»") for m in flagged):
                continue
            rows.append((ERROR, e, None))
        if not self.add_radio.isChecked() and self.c.profile(index.name):
            rows.append((ERROR, f"Ya existe un perfil llamado «{index.name}»; elige otro nombre.", None))
        rows.sort(key=lambda t: t[0] != ERROR)
        return result, rows

    def _fill_review(self) -> None:
        result, rows = self._issues()
        new = len(result.channels) - (len(self.current.channels) if self.add_radio.isChecked() else 0)
        if self.add_radio.isChecked():
            self.summary.setText(f"Se agregarán {new} curvas al perfil «{result.name}». "
                                 "Quedará con cambios sin guardar para que lo revises antes de guardar.")
        else:
            self.summary.setText(f"Se creará el perfil «{result.name}» con índice {result.index_mnemonic} "
                                 f"y {new} curvas.")
        self.issues.clear()
        p = palette_named(QApplication.instance().property("theme_name") or "dark")
        for level, text, row in rows:
            item = QListWidgetItem(("✗  " if level == ERROR else "⚠  ") + text)
            item.setData(Qt.ItemDataRole.UserRole, row)
            item.setForeground(QColor(p.danger_text if level == ERROR else p.warning_text))
            if row is not None:
                item.setToolTip("Doble clic o Enter para ir a la fila.")
            self.issues.addItem(item)
        if not rows:
            ok = QListWidgetItem("✓  Sin errores ni advertencias. Puedes aplicar.")
            ok.setForeground(QColor(p.success_text))
            self.issues.addItem(ok)
        self.apply_btn.setEnabled(not any(level == ERROR for level, _, _ in rows))

    def issues_text(self) -> str:
        return "\n".join(self.issues.item(i).text() for i in range(self.issues.count()))

    def _goto_issue(self, item: QListWidgetItem) -> None:
        row = item.data(Qt.ItemDataRole.UserRole)
        if row is None:
            self._go(1)
            return
        self.search.clear()
        self.table.setRowHidden(row, False)
        self._go(1)
        self.table.setCurrentCell(row, COL_MNEMONIC)
        self.table.scrollToItem(self.table.item(row, COL_MNEMONIC))

    def _apply(self) -> None:
        self.merged = self.add_radio.isChecked()
        self._result = apply(self.cands, self.index_profile(), self.current if self.merged else None)
        self.accept()

    def result_profile(self) -> Optional[MappingProfile]:
        return self._result

    def _on_frame(self, *_):
        self._refresh_live()

    def _refresh_live(self) -> None:
        """Fuentes con tramas recibidas; se mantiene la elegida."""
        names = self.c.frame_sources()
        current = self.live_combo.currentText()
        if names != [self.live_combo.itemText(i) for i in range(self.live_combo.count())]:
            self.live_combo.blockSignals(True)
            self.live_combo.clear()
            self.live_combo.addItems(names)
            if current in names:
                self.live_combo.setCurrentText(current)
            self.live_combo.blockSignals(False)
        tip = "" if names else "Ninguna fuente ha recibido tramas todavía. Inicia una en «Fuentes WITS0»."
        self.live_combo.setEnabled(bool(names))
        self.live_combo.setToolTip(tip)
        if hasattr(self, "src_live"):
            self.src_live.setEnabled(bool(names))
            self.src_live.setToolTip(tip)

