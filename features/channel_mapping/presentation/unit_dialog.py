"""
Diálogo «Unidad y offset» de un canal: en qué unidad llega, en cuál se envía y la calibración.

La regla es la del perfil: valor enviado = convertir(valor que llega) + offset, con el offset en la
unidad que se envía. Muestra la relación de conversión y prueba la regla con el valor en vivo.
"""
from dataclasses import replace
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QCompleter, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QVBoxLayout, QWidget,
)

from features.channel_mapping.domain.conversion import can_convert, relation, sources_for
from features.channel_mapping.domain.mapping import ChannelMapping, is_wits_null
from features.witsml_transmission.domain import units
from ui.fit import keep_placeholder_visible


def _number(text: str) -> Optional[float]:
    try:
        return float(text.strip().replace(",", "."))
    except ValueError:
        return None


def _show(value: float) -> str:
    return f"{value:.4f}".rstrip("0").rstrip(".") if value == value else "—"


def _num_text(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else repr(float(value))


def _unit_combo(items) -> QComboBox:
    combo = QComboBox()
    combo.setEditable(True)
    combo.addItems(list(items))
    completer = QCompleter(combo.model(), combo)
    completer.setFilterMode(Qt.MatchFlag.MatchContains)
    combo.setCompleter(completer)
    return combo


class UnitDialog(QDialog):
    def __init__(self, parent: Optional[QWidget], channel: ChannelMapping, live: Optional[str] = None,
                 live_source: str = "") -> None:
        super().__init__(parent)
        self._channel = channel
        self.setWindowTitle(f"Unidad y offset · {channel.mnemonic or channel.code}")
        root = QVBoxLayout(self)
        intro = QLabel(f"Canal {channel.code} · {channel.mnemonic}")
        intro.setObjectName("SectionTitle")
        root.addWidget(intro)

        form = QFormLayout()
        self.sends = _unit_combo(["", *units.all_units()])
        self.sends.setCurrentText(channel.unit)
        self.sends.setToolTip("Unidad de la curva en el servidor (diccionario WITSML)")
        self.arrives = _unit_combo([])
        self.arrives.setToolTip("Unidad en la que el equipo manda el dato")
        self._fill_arrives(channel.source_unit or channel.unit)
        self.relation = QLabel()
        self.relation.setObjectName("Muted")
        self.legacy = QCheckBox(f"Quitar factor heredado ×{channel.factor:g}")
        self.legacy.setToolTip("Perfiles anteriores multiplicaban por un factor. La calibración ahora solo "
                               "usa offset; si quitas el factor, elige la unidad en que llega el dato.")
        self.legacy.setVisible(channel.factor != 1.0)
        self.offset = QLineEdit(_num_text(channel.offset))
        self.offset.setToolTip("Calibración: se suma después de convertir")
        self.offset_unit = QLabel()
        offset_row = QHBoxLayout()
        offset_row.addWidget(self.offset, 1)
        offset_row.addWidget(self.offset_unit)
        form.addRow("Llega en", self.arrives)
        form.addRow("Se envía en", self.sends)
        form.addRow("", self.relation)
        form.addRow("", self.legacy)
        form.addRow("Offset", offset_row)
        self.range_min = QLineEdit("" if channel.valid_min is None else _num_text(channel.valid_min))
        self.range_max = QLineEdit("" if channel.valid_max is None else _num_text(channel.valid_max))
        for w, tip in ((self.range_min, "Mínimo"), (self.range_max, "Máximo")):
            w.setPlaceholderText("sin límite")
            w.setToolTip(f"{tip} del valor enviado. Fuera del rango se envía nulo (sensor dañado, trama "
                         "cortada). Vacío: sin límite.")
        self.range_unit = QLabel()
        range_row = QHBoxLayout()
        range_row.addWidget(self.range_min, 1)
        range_row.addWidget(QLabel("a"))
        range_row.addWidget(self.range_max, 1)
        range_row.addWidget(self.range_unit)
        form.addRow("Rango válido", range_row)
        root.addLayout(form)

        test = QFormLayout()
        self.sample = QLineEdit(live or "")
        self.sample.setPlaceholderText("Escribe un valor para probar")
        keep_placeholder_visible(self.sample)  # el texto de ayuda no se corta
        self.sample.setToolTip(f"Valor actual de {live_source}" if live_source and live else
                               "Valor de prueba en la unidad que llega")
        self.result = QLabel()
        self.result.setObjectName("Mono")
        self.result.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        sample_row = QHBoxLayout()
        sample_row.addWidget(self.sample, 1)
        sample_row.addWidget(QLabel("→"))
        sample_row.addWidget(self.result, 1)
        label = f"Ahora llega ({live_source})" if live_source and live else "Prueba"
        test.addRow(label, sample_row)
        root.addLayout(test)
        self.rule = QLabel()
        self.rule.setObjectName("Muted")
        self.rule.setWordWrap(True)
        root.addWidget(self.rule)
        self.problem = QLabel()
        self.problem.setObjectName("Error")
        self.problem.setWordWrap(True)
        root.addWidget(self.problem)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.ok_btn = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.ok_btn.setText("Aceptar")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        self.sends.currentTextChanged.connect(self._sends_changed)
        self.arrives.currentTextChanged.connect(self._refresh)
        self.offset.textChanged.connect(self._refresh)
        self.sample.textChanged.connect(self._refresh)
        self.legacy.toggled.connect(self._refresh)
        self.range_min.textChanged.connect(self._refresh)
        self.range_max.textChanged.connect(self._refresh)
        self._refresh()

    def _fill_arrives(self, keep: str) -> None:
        unit = self.sends.currentText().strip()
        self.arrives.blockSignals(True)
        self.arrives.clear()
        self.arrives.addItems(sources_for(unit) if unit else [])
        self.arrives.setCurrentText(keep)
        self.arrives.blockSignals(False)

    def _sends_changed(self) -> None:
        self._fill_arrives(self.arrives.currentText().strip())
        self._refresh()

    def channel(self) -> ChannelMapping:
        unit, src = self.sends.currentText().strip(), self.arrives.currentText().strip()
        factor = 1.0 if self.legacy.isChecked() else self._channel.factor
        return replace(self._channel, unit=unit, source_unit=src if src and src != unit else "",
                       offset=_number(self.offset.text()) or 0.0, factor=factor,
                       valid_min=_number(self.range_min.text()), valid_max=_number(self.range_max.text()))

    def _refresh(self) -> None:
        unit, src = self.sends.currentText().strip(), self.arrives.currentText().strip()
        problems = []
        if src and unit and src != unit and not can_convert(src, unit):
            problems.append(f"No se puede convertir {src} a {unit}: son magnitudes distintas.")
        if _number(self.offset.text() or "0") is None:
            problems.append(f"El offset «{self.offset.text()}» no es un número.")
        lo, hi = (w.text().strip() for w in (self.range_min, self.range_max))
        if (lo and _number(lo) is None) or (hi and _number(hi) is None):
            problems.append("El rango válido debe ser numérico (o vacío).")
        elif lo and hi and _number(lo) > _number(hi):
            problems.append("En el rango válido el mínimo debe ser menor que el máximo.")
        self.relation.setText(relation(src, unit) if src and src != unit else "Sin conversión.")
        self.offset_unit.setText(unit or "(sin unidad)")
        self.range_unit.setText(unit)
        self.rule.setText(f"Valor enviado = convertir(valor que llega) + offset. El offset está en "
                          f"{unit or 'la unidad que se envía'}.")
        self.problem.setText(" ".join(problems))
        self.problem.setVisible(bool(problems))
        self.ok_btn.setEnabled(not problems)
        if self.sample.text().strip() and is_wits_null(self.sample.text()):
            self.result.setText("nulo: se envía vacío, sin convertir ni sumar offset")
            return
        raw = _number(self.sample.text())
        if problems or raw is None:
            self.result.setText("—")
            return
        ch = self.channel()
        sent = ch.sent_value(raw)
        if sent is not None and not ch.in_range(sent):
            self.result.setText(f"{_show(sent)} {unit}: fuera del rango válido, se envía nulo")
            return
        self.result.setText(f"{_show(sent)} {unit}".strip() if sent is not None
                            else "nulo (no se puede convertir este valor)")
