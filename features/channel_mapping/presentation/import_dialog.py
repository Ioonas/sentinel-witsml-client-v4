"""Resumen de una importación de perfiles y fuentes: qué entra, con qué nombre y qué revisar."""
from typing import List, Optional, Sequence, Tuple

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QLabel, QListWidget, QListWidgetItem, QScrollArea, QVBoxLayout, QWidget,
)

from features.channel_mapping.domain.mapping import MappingProfile
from features.channel_mapping.domain.profile_io import ImportPlan
from features.wits0_ingestion.domain.sources import TRANSPORT_LABELS, SourceConfig


class ImportDialog(QDialog):
    def __init__(self, parent: Optional[QWidget], plan: ImportPlan, existing_profiles: Sequence[str] = ()) -> None:
        super().__init__(parent)
        self.plan = plan
        self._existing = set(existing_profiles)
        self.setWindowTitle("Importar perfiles")
        self.setMinimumWidth(640)
        root = QVBoxLayout(self)
        title = QLabel("Revisa lo que se va a importar")
        title.setObjectName("Subtitle")
        root.addWidget(title)
        root.addWidget(self._section("Perfiles de mapeo"))
        self.profile_list = QListWidget()
        self.profile_list.setWordWrap(True)
        self.profile_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        for planned in plan.profiles:
            item = QListWidgetItem()
            renamed = f" (antes «{planned.original_name}»)" if planned.name != planned.original_name else ""
            n = len(planned.profile.channels)
            text = f"{planned.name}{renamed} · {n} canal{'es' if n != 1 else ''} · "
            if planned.problems:
                more = f" (y {len(planned.problems) - 1} más)" if len(planned.problems) > 1 else ""
                text += f"por revisar\n   ⚠ {planned.problems[0]}{more}"
            else:
                text += "listo"
            item.setText(text)
            item.setToolTip("\n".join(planned.problems) or "Sin problemas.")
            item.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            item.setCheckState(Qt.CheckState.Checked)
            self.profile_list.addItem(item)
        root.addWidget(self.profile_list, 2)
        self.source_title = self._section("Fuentes WITS0 (sin destinos)")
        root.addWidget(self.source_title)
        self.source_list = QListWidget()
        self.source_list.setWordWrap(True)
        self.source_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        for s in plan.sources:
            item = QListWidgetItem(f"{s.name} · {TRANSPORT_LABELS[s.kind]} · perfil «{s.profile_name or '—'}»")
            item.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            item.setCheckState(Qt.CheckState.Checked)
            self.source_list.addItem(item)
        root.addWidget(self.source_list, 1)
        self.source_title.setVisible(bool(plan.sources))
        self.source_list.setVisible(bool(plan.sources))
        self.notes = QLabel("\n".join(f"• {n}" for n in plan.notes) or "Sin notas.")
        self.notes.setObjectName("Muted")
        self.notes.setWordWrap(True)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.notes)
        scroll.setMaximumHeight(160)
        root.addWidget(self._section("Notas de la conversión"))
        root.addWidget(scroll)
        self.warning = QLabel()
        self.warning.setObjectName("Warning")
        self.warning.setWordWrap(True)
        root.addWidget(self.warning)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.import_btn = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.import_btn.setText("Importar")
        self.import_btn.setObjectName("Primary")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        self.profile_list.itemChanged.connect(lambda _: self._validate())
        self.source_list.itemChanged.connect(lambda _: self._validate())
        self._validate()

    @staticmethod
    def _section(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("SectionTitle")
        return label

    def selection(self) -> Tuple[List[MappingProfile], List[SourceConfig]]:
        profiles = [p.profile for i, p in enumerate(self.plan.profiles)
                    if self.profile_list.item(i).checkState() == Qt.CheckState.Checked]
        sources = [s for i, s in enumerate(self.plan.sources)
                   if self.source_list.item(i).checkState() == Qt.CheckState.Checked]
        return profiles, sources

    def _validate(self) -> None:
        profiles, sources = self.selection()
        available = {p.name for p in profiles} | self._existing
        orphans = [s.name for s in sources if s.profile_name and s.profile_name not in available]
        if orphans:
            self.warning.setText("Estas fuentes usan un perfil que no se importará: " + ", ".join(orphans)
                                 + ". Marca su perfil o desmarca la fuente.")
        else:
            self.warning.setText("")
        self.warning.setVisible(bool(orphans))
        self.import_btn.setEnabled(bool(profiles or sources) and not orphans)
